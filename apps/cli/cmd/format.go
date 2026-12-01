package cmd

import (
	"io"
	"text/tabwriter"
	"time"

	"github.com/liuxuejin008/pong_code/apps/cli/internal/api"
)

const (
	developmentTask = "development"
	testingTask     = "testing"
	otherTask       = "other"
	unclassified    = "unclassified"
	taskTypeChoices = "development、testing 或 other"
)

func statusLabel(status string) string {
	switch status {
	case "todo":
		return "待办"
	case "doing":
		return "进行中"
	case "done":
		return "已完成"
	default:
		return status
	}
}

func taskLabel(item api.BoardItem) string {
	if item.ItemType == "bug" {
		return "缺陷"
	}
	return "任务"
}

func validTaskType(value string) bool {
	return value == developmentTask || value == testingTask || value == otherTask
}

func taskTypeLabel(value string) string {
	switch value {
	case developmentTask:
		return "研发"
	case testingTask:
		return "测试"
	case otherTask:
		return "其他"
	case "":
		return "未分类"
	default:
		return value
	}
}

func lateCreationLabel(issue api.Issue) string {
	switch issue.TaskType.Name() {
	case developmentTask:
		if issue.AfterDevelopmentDeadline {
			return "研发后创建"
		}
	case testingTask:
		if issue.AfterTestingDeadline {
			return "测试后创建"
		}
	}
	return ""
}

func beijingToday(now time.Time) string {
	return now.UTC().Add(8 * time.Hour).Format(time.DateOnly)
}

func taskOverdueLabel(item api.BoardItem, sprint api.Sprint, today string) string {
	if item.ItemType == "bug" || sprint.Status == "closed" || (item.Status != "todo" && item.Status != "doing") {
		return ""
	}
	switch item.TaskType.Name() {
	case developmentTask:
		if sprint.DevelopmentDeadline != "" && today > sprint.DevelopmentDeadline {
			return "研发超期未完成"
		}
	case testingTask:
		if sprint.TestingDeadline != "" && today > sprint.TestingDeadline {
			return "测试超期未完成"
		}
	}
	return ""
}

func sprintDeadlineLabels(sprint api.Sprint) (string, string) {
	development, testing := sprint.DevelopmentDeadline, sprint.TestingDeadline
	if development == "" {
		development = "还未评估"
	}
	if testing == "" {
		testing = "未设置"
	}
	return development, testing
}

func newTable(output io.Writer) *tabwriter.Writer {
	return tabwriter.NewWriter(output, 0, 4, 2, ' ', 0)
}
