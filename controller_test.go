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
