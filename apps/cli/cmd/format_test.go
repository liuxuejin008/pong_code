package cmd

import (
	"testing"
	"time"

	"github.com/liuxuejin008/pong_code/apps/cli/internal/api"
)

func TestTaskOverdueAtBeijingDateBoundary(t *testing.T) {
	beforeMidnight := time.Date(2026, time.November, 29, 15, 59, 59, 0, time.UTC)
	afterMidnight := beforeMidnight.Add(time.Second)
	for _, test := range []struct {
		name, taskType, status, itemType, sprintStatus, dev, qa, want string
		now                                                           time.Time
	}{
		{"deadline day", developmentTask, "todo", "task", "active", "2026-11-29", "", "", beforeMidnight},
		{"next day", developmentTask, "todo", "task", "active", "2026-11-29", "", "研发超期未完成", afterMidnight},
		{"testing uses its own deadline", testingTask, "doing", "task", "active", "2026-11-28", "2026-11-30", "", afterMidnight},
		{"testing overdue", testingTask, "doing", "task", "active", "2026-11-28", "2026-11-29", "测试超期未完成", afterMidnight},
		{"done task", testingTask, "done", "task", "active", "2026-11-28", "2026-11-29", "", afterMidnight},
		{"closed sprint", developmentTask, "doing", "task", "closed", "2026-11-29", "", "", afterMidnight},
		{"no deadline", developmentTask, "todo", "task", "active", "", "", "", afterMidnight},
		{"bug", developmentTask, "todo", "bug", "active", "2026-11-29", "", "", afterMidnight},
	} {
		t.Run(test.name, func(t *testing.T) {
			item := api.BoardItem{Issue: api.Issue{Status: test.status, ItemType: test.itemType, TaskType: api.TaskType{Value: &test.taskType, Present: true}}}
			sprint := api.Sprint{Status: test.sprintStatus, DevelopmentDeadline: test.dev, TestingDeadline: test.qa}
			if got := taskOverdueLabel(item, sprint, beijingToday(test.now)); got != test.want {
				t.Errorf("reminder = %q, want %q", got, test.want)
			}
		})
	}
}
