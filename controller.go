// InferGuard supports the Compose lab and isolated Kind model failover. Run from the project root.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"math"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

type series map[string]float64

type snapshot struct {
	up, timestamps, rates, alerts series
	delay, rejected, drift series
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
		{&s.delay, `inferguard_service_delay_ms{job="inferguard"}`},
		{&s.rejected, `increase(inferguard_rejected_total{job="inferguard"}[10s])`},
		{&s.drift, `ALERTS{job="inferguard",alertname="WorkerDelayDrift",alertstate="firing"}`},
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
	target, changed := "", ""
	busy := 0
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
			delay, configured := s.delay[w]
			rejected, measured := s.rejected[w]
			if !configured || !measured || rejected < 0 {
				return "", "missing worker metrics"
			}
			if rejected > 0 {
				busy++
			}
			if delay != 40 {
				if changed != "" || delay != 160 {
					return "", "unexpected configuration, review required"
				}
				changed = w
			}
			if s.rates[w] <= 0 {
				return "", "peer throughput unconfirmed"
			}
		default:
			return "", "invalid health value"
		}
	}
	if busy > 0 {
		if changed != "" || target != "" || len(s.drift)+len(s.alerts) > 0 {
			return "", "mixed incident, review required"
		}
		if busy >= 2 {
			return "", "fleet saturation, review capacity or reduce admission"
		}
		return "", "isolated queue saturation, inspect routing"
	}
	if changed != "" || len(s.drift) > 0 {
		if changed == "" || target != "" || len(s.alerts) != 0 || len(s.drift) != 1 || s.drift[changed] != 1 {
			return "", "conflicting or pending drift evidence"
		}
		peerRate := 0.0
		for _, w := range workers {
			if w != changed {
				peerRate += s.rates[w]
			}
		}
		if s.rates[changed] >= peerRate/4 {
			return "", "drift without confirmed throughput loss"
		}
		return changed, "isolated delay drift"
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

var expectedPlan = flag.String("expect", "", "only execute this exact action:worker in Compose mode")

func matchesPlan(target, reason, plan string) bool {
	if plan == "" {
		return true
	}
	if target != "worker1" && target != "worker2" && target != "worker3" {
		return false
	}
	return (reason == "isolated scrape failure" && plan == "start:"+target) ||
		(reason == "isolated delay drift" && plan == "reset-delay:"+target)
}

func control(ctx context.Context, apply bool) error {
	var started, previous, action string
	var lastStamp float64
	clean := 0
	for {
		s, err := observe(ctx)
		if err != nil {
			return fmt.Errorf("review required: %w", err)
		}
		target, reason := diagnose(s, float64(time.Now().UnixMilli())/1000)
		if started == "" && !matchesPlan(target, reason, *expectedPlan) {
			return errors.New("review required: requested plan does not match fresh diagnosis")
		}
		if reason != previous {
			log.Printf("diagnosis=%q target=%q", reason, target)
			previous = reason
		}
		if started != "" {
			if reason != "healthy" || (action == "reset-delay" && s.rates[started] < 12) {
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
			action = "start"
			expected := "exited"
			args := []string{"start", target}
			if reason == "isolated delay drift" {
				action, expected = "reset-delay", "running"
				args = []string{"exec", "-T", target, "python", "-c", "import os,signal; os.kill(1, signal.SIGUSR2)"}
			}
			state, err := compose(ctx, "ps", "--all", "--format", "{{.State}}", target)
			if err != nil || state != expected {
				return fmt.Errorf("review required: %s state=%q, expected one %s container", target, state, expected)
			}
			if !apply {
				log.Printf("dry run: would %s %s", action, target)
				return nil
			}
			// Refresh evidence immediately before the only allowed write.
			fresh, err := observe(ctx)
			if err != nil {
				return err
			}
			if next, why := diagnose(fresh, float64(time.Now().UnixMilli())/1000); next != target || why != reason {
				return errors.New("review required: evidence changed")
			}
			log.Printf("action=%s worker=%s state=%s", action, target, state)
			if _, err := compose(ctx, args...); err != nil {
				return fmt.Errorf("%s failed: %w", action, err)
			}
			started = target
			lastStamp = fresh.timestamps[target]
		} else if strings.Contains(reason, "saturation") || strings.Contains(reason, "review required") {
			log.Print("withholding changes")
			return nil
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

type modelEvidence struct {
	Live     string
	Failures int
	Fallback string
	Tokens   int
}

func eligible(e modelEvidence) bool {
	return e.Live == "candidate" && e.Failures == 2 && e.Fallback == "stable" && e.Tokens == 8
}

// Use only the disposable cluster. Python renders a fixed workflow, never a
// user-provided command or manifest from the model response.
func argoRecovery(ctx context.Context, apply bool) error {
	if os.Getenv("IG_EPHEMERAL_CLUSTER") != "yes" || os.Getenv("KUBECONFIG") == "" {
		return errors.New("use the isolated Kind drill")
	}
	kube := func(args ...string) *exec.Cmd {
		return exec.CommandContext(ctx, "kubectl", append([]string{"--context", "kind-inferguard-ci", "-n", "argo"}, args...)...)
	}
	probe := func() (modelEvidence, error) {
		var e modelEvidence
		cmd := kube("exec", "deployment/ig-stable", "--", "python", "model_lab.py", "probe")
		cmd.Stderr = os.Stderr
		data, err := cmd.Output()
		if err != nil {
			return e, err
		}
		err = json.Unmarshal(data, &e)
		log.Printf("model probe: %+v", e)
		return e, err
	}
	e, err := probe()
	if err != nil {
		return err
	}
	if !eligible(e) {
		log.Print("withholding routing changes")
		return nil
	}
	if !apply {
		log.Print("dry run: would submit ig-model-recovery")
		return nil
	}
	render := exec.CommandContext(ctx, "python3", "kube_lab.py", "--render-recovery")
	render.Stderr = os.Stderr
	manifest, err := render.Output()
	if err != nil {
		return err
	}
	next, err := probe()
	if err != nil || next != e {
		return errors.New("model evidence changed, no workflow submitted")
	}
	cmd := kube("create", "-f", "-")
	cmd.Stdin = bytes.NewReader(manifest)
	cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
	return cmd.Run()
}

func main() {
	argo := flag.Bool("argo-lab", false, "probe model availability in the isolated Kind lab")
	apply := flag.Bool("apply", false, "arm one recovery action for up to 90 seconds in the local lab")
	flag.Parse()
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	run := control
	if *argo {
		if *expectedPlan != "" {
			log.Fatal("Compose plan cannot authorize an Argo change")
		}
		run = argoRecovery
	}
	if err := run(ctx, *apply); err != nil {
		log.Fatal(err)
	}
}
