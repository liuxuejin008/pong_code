package cmd_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"

	"github.com/liuxuejin008/pong_code/apps/cli/internal/config"
)

func TestTaskWorklogAdd(t *testing.T) {
	t.Setenv("PONGCODE_TOKEN", "cli-token")
	for _, test := range []struct {
		name      string
		args      []string
		payload   map[string]any
		status    int
		response  string
		output    string
		errorText string
	}{
		{
			name: "server chooses date", args: []string{"40", "--hours", "1.5"},
			payload: map[string]any{"hours": 1.5, "description": ""}, status: http.StatusCreated,
			response: `{"log":{"id":7,"date":"2026-11-29","hours":1.5},"issue":{"id":40,"time_spent":3.5}}`,
			output:   "已登记任务 40 的工时（记录 ID 7）：2026-11-29，1.5 小时；任务累计 3.5 小时",
		},
		{
			name: "explicit date", args: []string{"40", "--hours", "0.5", "--date", "2026-11-28", "--description", "接口联调"},
			payload: map[string]any{"hours": 0.5, "date": "2026-11-28", "description": "接口联调"}, status: http.StatusCreated,
			response: `{"log":{"id":8,"date":"2026-11-28","hours":0.5},"issue":{"id":40,"time_spent":4}}`,
			output:   "已登记任务 40 的工时（记录 ID 8）：2026-11-28，0.5 小时；任务累计 4.0 小时",
		},
		{
			name: "permission denied", args: []string{"40", "--hours", "1"},
			payload: map[string]any{"hours": 1.0, "description": ""}, status: http.StatusForbidden,
			response: `{"error":"无权访问"}`, errorText: "HTTP 403）：无权访问",
		},
		{
			name: "unconfirmed write", args: []string{"40", "--hours", "1"},
			payload: map[string]any{"hours": 1.0, "description": ""}, status: http.StatusCreated,
			response: `{"issue":{"id":40}}`, errorText: "勿直接重试",
		},
		{name: "missing hours", args: []string{"40"}, errorText: "--hours"},
		{name: "zero hours", args: []string{"40", "--hours", "0"}, errorText: "--hours"},
		{name: "negative hours", args: []string{"40", "--hours=-1"}, errorText: "--hours"},
		{name: "NaN", args: []string{"40", "--hours=NaN"}, errorText: "有限数字"},
		{name: "infinite hours", args: []string{"40", "--hours=+Inf"}, errorText: "有限数字"},
		{name: "invalid date", args: []string{"40", "--hours", "1", "--date", "2026-02-29"}, errorText: "YYYY-MM-DD"},
		{name: "invalid task ID", args: []string{"VYX-001", "--hours", "1"}, errorText: "任务 ID 必须是正整数"},
	} {
		t.Run(test.name, func(t *testing.T) {
			var requests int
			server := httptest.NewServer(http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
				requests++
				if test.payload == nil || request.Method != "POST" || request.URL.Path != "/api/issues/40/worklogs" {
					t.Errorf("unexpected request %s %s", request.Method, request.URL.Path)
					http.NotFound(writer, request)
					return
				}
				if got := request.Header.Get("Authorization"); got != "Bearer cli-token" {
					t.Errorf("Authorization = %q", got)
				}
				var body map[string]any
				if err := json.NewDecoder(request.Body).Decode(&body); err != nil || !reflect.DeepEqual(body, test.payload) {
					t.Errorf("body = %#v, want %#v, error = %v", body, test.payload, err)
				}
				writer.WriteHeader(test.status)
				_, _ = writer.Write([]byte(test.response))
			}))
			defer server.Close()
			path := tempConfig(t, config.Config{})
			output, err := runCommand(t, nil, append([]string{"--config", path, "--server", server.URL, "task", "worklog", "add"}, test.args...)...)
			if test.errorText == "" {
				if err != nil || strings.TrimSpace(output) != test.output {
					t.Fatalf("error = %v, output = %q, want %q", err, output, test.output)
				}
			} else if err == nil || !strings.Contains(err.Error(), test.errorText) || strings.Contains(output, "已登记") {
				t.Fatalf("error = %v, output = %q, want error %q without success", err, output, test.errorText)
			}
			if (test.payload == nil && requests != 0) || (test.payload != nil && requests != 1) {
				t.Fatalf("unexpected request count: %d", requests)
			}
		})
	}
}
