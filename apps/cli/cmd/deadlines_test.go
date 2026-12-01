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

func TestTaskClassificationWrites(t *testing.T) {
	t.Setenv("PONGCODE_TOKEN", "cli-token")
	for _, test := range []struct {
		name, method, path, response, output, errorText string
		args                                            []string
		sendType                                        bool
		value                                           any
	}{
		{"create testing", "POST", "/api/projects/10/issues", `"task_type":"testing","after_testing_deadline":true,`, "提醒：测试后创建", "", []string{"create", "--title", "QA", "--type", "testing"}, true, "testing"},
		{"create other", "POST", "/api/projects/10/issues", `"task_type":"other","after_development_deadline":true,`, "任务分类：其他", "", []string{"create", "--title", "Ops", "--type", "other"}, true, "other"},
		{"create old server", "POST", "/api/projects/10/issues", "", "", "勿直接重试创建", []string{"create", "--title", "QA"}, true, "development"},
		{"change", "PUT", "/api/issues/40", `"task_type":"testing",`, "任务分类：测试", "", []string{"update", "40", "--type", "testing"}, true, "testing"},
		{"unchanged", "PUT", "/api/issues/40", `"task_type":"development",`, "已更新任务 CLI-001", "", []string{"update", "40", "--status", "done"}, false, nil},
		{"clear", "PUT", "/api/issues/40", `"task_type":null,`, "任务分类：未分类", "", []string{"update", "40", "--clear-type"}, true, nil},
		{"clear old server", "PUT", "/api/issues/40", "", "", "服务端未确认", []string{"update", "40", "--clear-type"}, true, nil},
		{"unchanged type", "PUT", "/api/issues/40", `"task_type":"development",`, "", "服务端未确认", []string{"update", "40", "--type", "testing"}, true, "testing"},
		{"invalid create", "", "", "", "", "任务分类必须是", []string{"create", "--title", "QA", "--type", "unclassified"}, false, nil},
		{"invalid update", "", "", "", "", "任务分类必须是", []string{"update", "40", "--type", ""}, false, nil},
		{"conflict", "", "", "", "", "不能同时使用", []string{"update", "40", "--type", "other", "--clear-type"}, false, nil},
	} {
		t.Run(test.name, func(t *testing.T) {
			var requests int
			server := httptest.NewServer(http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
				requests++
				if request.Method != test.method || request.URL.Path != test.path {
					t.Errorf("unexpected request %s %s", request.Method, request.URL.Path)
					http.NotFound(writer, request)
					return
				}
				var payload map[string]any
				if err := json.NewDecoder(request.Body).Decode(&payload); err != nil {
					t.Errorf("decode body: %v", err)
				}
				if value, present := payload["task_type"]; present != test.sendType || value != test.value {
					t.Errorf("task_type = (%#v, %v), want (%#v, %v)", value, present, test.value, test.sendType)
				}
				_, _ = writer.Write([]byte(`{` + test.response + `"id":40,"item_code":"CLI-001"}`))
			}))
			defer server.Close()
			path := tempConfig(t, config.Config{ProjectID: 10, SprintID: 20})
			output, err := runCommand(t, nil, append([]string{"--config", path, "--server", server.URL, "task"}, test.args...)...)
			if test.errorText == "" {
				if err != nil || !strings.Contains(output, test.output) {
					t.Fatalf("error = %v, output = %q, want %q", err, output, test.output)
				}
			} else if err == nil || !strings.Contains(err.Error(), test.errorText) || strings.Contains(output, "已创建任务") || strings.Contains(output, "已更新任务") {
				t.Fatalf("error = %v, output = %q, want error %q without success", err, output, test.errorText)
			}
			if test.name == "create other" && strings.Contains(output, "后创建") {
				t.Fatalf("非研发测试任务不应出现后创建提醒：%q", output)
			}
			if (test.method == "" && requests != 0) || (test.method != "" && requests != 1) {
				t.Fatalf("unexpected request count: %d", requests)
			}
		})
	}
}

func TestSprintCreateDates(t *testing.T) {
	t.Setenv("PONGCODE_TOKEN", "cli-token")
	for _, test := range []struct {
		name, start, end, dev, qa, errorText string
	}{
		{"four dates", "2026-11-24", "2026-12-09", "2026-11-26", "2026-11-28", ""},
		{"optional deadlines", "2026-11-24", "2026-12-09", "", "", ""},
		{"invalid calendar date", "2026-11-24", "2026-12-09", "2026-02-30", "", "YYYY-MM-DD"},
		{"inverted range", "2026-12-09", "2026-11-24", "", "", "开始日期不能晚于结束日期"},
		{"inverted deadlines", "2026-11-24", "2026-12-09", "2026-11-29", "2026-11-28", "研发截止日期不能晚于测试截止日期"},
	} {
		t.Run(test.name, func(t *testing.T) {
			args := []string{"sprint", "create", "--name", "验收", "--start-date", test.start, "--end-date", test.end}
			want := map[string]string{"name": "验收", "start_date": test.start, "end_date": test.end}
			if test.dev != "" {
				args = append(args, "--development-deadline", test.dev)
				want["development_deadline"] = test.dev
			}
			if test.qa != "" {
				args = append(args, "--testing-deadline", test.qa)
				want["testing_deadline"] = test.qa
			}
			server := httptest.NewServer(http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
				if test.errorText != "" || request.Method != "POST" || request.URL.Path != "/api/projects/10/sprints" {
					t.Errorf("unexpected request %s %s", request.Method, request.URL.Path)
					http.NotFound(writer, request)
					return
				}
				var payload map[string]string
				if err := json.NewDecoder(request.Body).Decode(&payload); err != nil || !reflect.DeepEqual(payload, want) {
					t.Errorf("body = %#v, want %#v, error = %v", payload, want, err)
				}
				sprint := map[string]any{"id": 20, "development_deadline": nil, "testing_deadline": nil}
				for key, value := range want {
					sprint[key] = value
				}
				if err := json.NewEncoder(writer).Encode(map[string]any{"sprint": sprint}); err != nil {
					t.Errorf("encode response: %v", err)
				}
			}))
			defer server.Close()
			path := tempConfig(t, config.Config{ProjectID: 10})
			output, err := runCommand(t, nil, append([]string{"--config", path, "--server", server.URL}, args...)...)
			if test.errorText == "" {
				if err != nil || !strings.Contains(output, "已创建迭代 验收（ID 20）") {
					t.Fatalf("error = %v, output = %q", err, output)
				}
			} else if err == nil || !strings.Contains(err.Error(), test.errorText) {
				t.Fatalf("error = %v, want %q", err, test.errorText)
			}
		})
	}
}

func TestBoardAndTaskListDeadlineOutput(t *testing.T) {
	t.Setenv("PONGCODE_TOKEN", "cli-token")
	server := httptest.NewServer(http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
		const sprint = `{"id":20,"start_date":"2020-01-01","development_deadline":"2020-01-02","testing_deadline":"2020-01-03","end_date":"2020-01-04"}`
		switch request.URL.Path {
		case "/api/projects/10":
			_, _ = writer.Write([]byte(`{"sprints":[` + sprint + `,{"id":21,"development_deadline":null}]}`))
		case "/api/issues/2":
			_, _ = writer.Write([]byte(`{"issue":{"id":2,"task_type":"testing","after_testing_deadline":true}}`))
		case "/api/projects/10/board":
			_, _ = writer.Write([]byte(`{"has_sprint":true,"sprint":` + sprint + `,"swimlanes":[{
				"todo":[{"id":1,"item_code":"DEV-A","status":"todo","item_type":"task","task_type":"development","after_development_deadline":true},
				        {"id":3,"item_code":"OTHER-A","status":"todo","item_type":"task","task_type":"other"},
				        {"id":4,"item_code":"UNTYPED-A","status":"todo","item_type":"task","task_type":null},
				        {"id":6,"item_code":"BUG-A","status":"open","board_status":"todo","item_type":"bug","priority":"normal"}],
				"doing":[{"id":2,"item_code":"QA-A","status":"doing","item_type":"task","task_type":"testing"}],
				"done":[{"id":5,"item_code":"DONE-A","status":"done","item_type":"task","task_type":"testing"}]
			}]}`))
		default:
			t.Errorf("unexpected request %s %s", request.Method, request.URL.Path)
			http.NotFound(writer, request)
		}
	}))
	defer server.Close()
	path := tempConfig(t, config.Config{ProjectID: 10})
	for _, test := range []struct {
		args         []string
		want, absent []string
	}{
		{[]string{"board", "show"}, []string{"开始：2020-01-01 → 研发：2020-01-02 → 测试：2020-01-03 → 结束：2020-01-04", "缺陷", "BUG-A", "研发超期未完成", "测试超期未完成"}, []string{"后创建"}},
		{[]string{"task", "list"}, []string{"共 5 个任务", "未分类", "研发超期未完成", "测试超期未完成"}, []string{"BUG-A", "后创建"}},
		{[]string{"task", "list", "--type", "testing", "--status", "doing"}, []string{"QA-A", "共 1 个任务"}, []string{"DONE-A", "DEV-A", "UNTYPED-A"}},
		{[]string{"task", "list", "--type", "unclassified"}, []string{"UNTYPED-A", "共 1 个任务"}, []string{"QA-A", "OTHER-A", "超期未完成"}},
		{[]string{"sprint", "list"}, []string{"2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04", "还未评估", "未设置"}, nil},
		{[]string{"task", "show", "2"}, []string{"任务分类", "测试后创建"}, []string{"研发后创建", "超期未完成"}},
	} {
		t.Run(strings.Join(test.args, " "), func(t *testing.T) {
			output, err := runCommand(t, nil, append([]string{"--config", path, "--server", server.URL}, test.args...)...)
			if err != nil {
				t.Fatalf("error = %v, output = %q", err, output)
			}
			for _, label := range test.want {
				if !strings.Contains(output, label) {
					t.Errorf("missing %q in %q", label, output)
				}
				if strings.HasSuffix(label, "超期未完成") && strings.Count(output, label) != 1 {
					t.Errorf("want one %q in %q", label, output)
				}
			}
			for _, label := range test.absent {
				if strings.Contains(output, label) {
					t.Errorf("unexpected %q in %q", label, output)
				}
			}
		})
	}
}
