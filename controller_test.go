package main

import "testing"

func TestDiagnosis(t *testing.T) {
	for _, tc := range []struct {
		name string
		edit func(snapshot)
		want string
	}{
		{"isolated outage", func(s snapshot) {}, "worker3"},
		{"two outages", func(s snapshot) { s.up["worker2"] = 0 }, ""},
		{"stale sample", func(s snapshot) { s.timestamps["worker3"] = 90 }, ""},
		{"missing worker", func(s snapshot) { delete(s.up, "worker2") }, ""},
		{"unknown worker", func(s snapshot) { delete(s.up, "worker3"); s.up["other"] = 0 }, ""},
		{"idle peer", func(s snapshot) { s.rates["worker1"] = 0 }, ""},
		{"wrong alert", func(s snapshot) { delete(s.alerts, "worker3"); s.alerts["worker1"] = 1 }, ""},
		{"pending alert", func(s snapshot) { delete(s.alerts, "worker3") }, ""},
		{"healthy", func(s snapshot) { s.up["worker3"] = 1; delete(s.alerts, "worker3") }, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			s := snapshot{
				delay:      series{"worker1": 40, "worker2": 40, "worker3": 40},
				rejected:   series{"worker1": 0, "worker2": 0, "worker3": 0},
				up:         series{"worker1": 1, "worker2": 1, "worker3": 0},
				timestamps: series{"worker1": 99, "worker2": 99, "worker3": 99},
				rates:      series{"worker1": 12, "worker2": 15, "worker3": 1},
				alerts:     series{"worker3": 1},
			}
			if got, _ := diagnose(s, 100); got != "worker3" {
				t.Fatal("invalid fixture")
			}
			tc.edit(s)
			if got, why := diagnose(s, 100); got != tc.want {
				t.Fatalf("got %q (%s), expected %q", got, why, tc.want)
			}
		})
	}
}

func TestCapacityAndDrift(t *testing.T) {
	for _, tc := range []struct {
		name, target, reason string
		edit func(snapshot)
	}{
		{"drift", "worker2", "isolated delay drift", func(s snapshot) {}},
		{"pending", "", "conflicting or pending drift evidence", func(s snapshot) { delete(s.drift, "worker2") }},
		{"unconfirmed", "", "drift without confirmed throughput loss", func(s snapshot) { s.rates["worker2"] = 21 }},
		{"mixed", "", "mixed incident, review required", func(s snapshot) { s.rejected["worker3"] = 1 }},
		{"missing", "", "missing worker metrics", func(s snapshot) { delete(s.delay, "worker1") }},
		{"multiple", "", "unexpected configuration, review required", func(s snapshot) { s.delay["worker3"] = 160 }},
		{"hot worker", "", "isolated queue saturation, inspect routing", func(s snapshot) {
			s.delay["worker2"] = 40
			delete(s.drift, "worker2")
			s.rejected["worker2"] = 2
		}},
		{"fleet", "", "fleet saturation, review capacity or reduce admission", func(s snapshot) {
			s.delay["worker2"] = 40
			delete(s.drift, "worker2")
			s.rejected["worker1"], s.rejected["worker2"] = 3, 5
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			s := snapshot{
				up: series{"worker1": 1, "worker2": 1, "worker3": 1},
				timestamps: series{"worker1": 99, "worker2": 99, "worker3": 99},
				rates: series{"worker1": 24, "worker2": 6, "worker3": 24},
				delay: series{"worker1": 40, "worker2": 160, "worker3": 40},
				drift: series{"worker2": 1},
				rejected: series{"worker1": 0, "worker2": 0, "worker3": 0},
			}
			tc.edit(s)
			if got, why := diagnose(s, 100); got != tc.target || why != tc.reason {
				t.Fatalf("got %q (%s)", got, why)
			}
		})
	}
}

func TestPlanBinding(t *testing.T) {
	for _, tc := range []struct {
		worker, why, plan string
		want bool
	}{
		{"worker2", "isolated delay drift", "reset-delay:worker2", true},
		{"worker2", "isolated delay drift", "reset-delay:worker3", false},
		{"worker2", "isolated delay drift", "start:worker2", false},
		{"worker3", "isolated scrape failure", "start:worker3", true},
		{"", "healthy", "start:worker3", false},
		{"worker4", "isolated scrape failure", "start:worker4", false},
	} {
		if matchesPlan(tc.worker, tc.why, tc.plan) != tc.want {
			t.Fatalf("unexpected authorization for %+v", tc)
		}
	}
}
