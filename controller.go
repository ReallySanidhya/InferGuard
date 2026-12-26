// InferGuard watches a single local Compose lab. Run from the project root.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"math"
	"net/http"
	"net/url"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

type series map[string]float64

type snapshot struct {
	up, timestamps, rates, alerts series
}

var workers = []string{"worker1", "worker2", "worker3"}

func query(ctx context.Context, expr string) (series, error) {
	endpoint := "http://127.0.0.1:9090/api/v1/query?query=" + url.QueryEscape(expr)
	req, err := http.NewRequestWithContext(ctx, "GET", endpoint, nil)
	if err != nil {
		return nil, err
	}
	client := http.Client{Timeout: 3 * time.Second}
	res, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer res.Body.Close()
	var reply struct {
		Status string
		Data   struct {
			ResultType string
			Result     []struct {
				Metric map[string]string
				Value  []json.RawMessage
			}
		}
	}
	if res.StatusCode != 200 || json.NewDecoder(res.Body).Decode(&reply) != nil ||
		reply.Status != "success" || reply.Data.ResultType != "vector" {
		return nil, errors.New("invalid Prometheus response")
	}
	values := series{}
	for _, row := range reply.Data.Result {
		instance := row.Metric["instance"]
		name := strings.TrimSuffix(instance, ":8080")
		var raw string
		_, duplicate := values[name]
		if duplicate || instance != name+":8080" || len(row.Value) != 2 ||
			json.Unmarshal(row.Value[1], &raw) != nil {
			return nil, errors.New("ambiguous metric series")
		}
		v, err := strconv.ParseFloat(raw, 64)
		if err != nil || math.IsNaN(v) || math.IsInf(v, 0) {
			return nil, errors.New("non-finite metric")
		}
		values[name] = v
	}
	return values, nil
}

func observe(ctx context.Context) (snapshot, error) {
	var s snapshot
	for _, q := range []struct {
		dest *series
		expr string
	}{
		{&s.up, `up{job="inferguard"}`},
		{&s.rates, `rate(inferguard_completed_total{job="inferguard"}[10s])`},
		{&s.alerts, `ALERTS{job="inferguard",alertname="WorkerUnavailable",alertstate="firing"}`},
		{&s.timestamps, `timestamp(up{job="inferguard"})`},
	} {
		data, err := query(ctx, q.expr)
		if err != nil {
			return s, err
		}
		*q.dest = data
	}
	return s, nil
}

// Only names from the fixed inventory may become Docker arguments.
func diagnose(s snapshot, now float64) (string, string) {
	if len(s.up) != len(workers) || len(s.timestamps) != len(workers) {
		return "", "incomplete inventory"
	}
	target := ""
	for _, w := range workers {
		value, ok := s.up[w]
		stamp, seen := s.timestamps[w]
		if !ok || !seen || stamp > now+1 || now-stamp > 6 {
			return "", "missing or stale scrape"
		}
		switch value {
		case 0:
			if target != "" {
				return "", "multiple workers unavailable"
			}
			target = w
		case 1:
			if s.rates[w] <= 0 {
				return "", "peer throughput unconfirmed"
			}
		default:
			return "", "invalid health value"
		}
	}
	if target == "" && len(s.alerts) == 0 {
		return "", "healthy"
	}
	if target == "" || len(s.alerts) != 1 || s.alerts[target] != 1 {
		return "", "waiting for matching alert"
	}
	return target, "isolated scrape failure"
}

func compose(ctx context.Context, args ...string) (string, error) {
	cmd := exec.CommandContext(ctx, "docker", append([]string{"compose", "-f", "compose.yaml", "-p", "inferguard"}, args...)...)
	out, err := cmd.Output()
	return strings.TrimSpace(string(out)), err
}

func control(ctx context.Context, apply bool) error {
	var started, previous string
	var lastStamp float64
	clean := 0
	for {
		s, err := observe(ctx)
		if err != nil {
			return fmt.Errorf("review required: %w", err)
		}
		target, reason := diagnose(s, float64(time.Now().UnixMilli())/1000)
		if reason != previous {
			log.Printf("diagnosis=%q target=%q", reason, target)
			previous = reason
		}
		if started != "" {
			if reason != "healthy" {
				clean = 0
			} else if s.timestamps[started] > lastStamp {
				lastStamp = s.timestamps[started]
				clean++
				log.Printf("verification=%d/2 worker=%s jobs_per_second=%.2f", clean, started, s.rates[started])
				if clean == 2 {
					log.Printf("recovered worker=%s", started)
					return nil
				}
			}
		} else if target != "" {
			state, err := compose(ctx, "ps", "--all", "--format", "{{.State}}", target)
			if err != nil || state != "exited" {
				return fmt.Errorf("review required: %s state=%q, expected one exited container", target, state)
			}
			if !apply {
				log.Printf("dry run: would start %s", target)
				return nil
			}
			// Refresh evidence immediately before the only allowed write.
			fresh, err := observe(ctx)
			if err != nil {
				return err
			}
			if next, _ := diagnose(fresh, float64(time.Now().UnixMilli())/1000); next != target {
				return errors.New("review required: evidence changed")
			}
			log.Printf("action=start worker=%s state=exited", target)
			if _, err := compose(ctx, "start", target); err != nil {
				return fmt.Errorf("start failed: %w", err)
			}
			started = target
			lastStamp = fresh.timestamps[target]
		} else if !apply {
			log.Print("dry run: no action")
			return nil
		}
		select {
		case <-ctx.Done():
			return errors.New("review required: deadline reached")
		case <-time.After(2 * time.Second):
		}
	}
}

func main() {
	apply := flag.Bool("apply", false, "arm one start for up to 90 seconds in the local lab")
	flag.Parse()
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	if err := control(ctx, *apply); err != nil {
		log.Fatal(err)
	}
}
