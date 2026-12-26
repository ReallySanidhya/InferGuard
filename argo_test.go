package main

import "testing"

func TestModelGuard(t *testing.T) {
	for _, tc := range []struct {
		e modelEvidence
		ok bool
	}{
		{modelEvidence{"candidate", 2, "stable", 8}, true},
		{modelEvidence{"candidate", 1, "stable", 8}, false},
		{modelEvidence{"candidate", 0, "stable", 8}, false},
		{modelEvidence{"candidate", 2, "stable", 7}, false},
		{modelEvidence{"candidate", 2, "broken", 8}, false},
		{modelEvidence{"stable", 2, "stable", 8}, false},
	} {
		if eligible(tc.e) != tc.ok {
			t.Fatalf("wrong routing decision: %+v", tc.e)
		}
	}
}
