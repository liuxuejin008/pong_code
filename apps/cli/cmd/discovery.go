package cmd

import (
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/liuxuejin008/pong_code/apps/cli/internal/api"
	"github.com/spf13/cobra"
)

func addDiscoveryCommands(root *cobra.Command) {
	orgCmd := &cobra.Command{
		Use:   "org",
		Short: "查看组织",
	}
	orgCmd.AddCommand(&cobra.Command{
		Use:   "list",
		Short: "列出可访问组织",
		RunE: func(cmd *cobra.Command, args []string) error {
			runtime, err := newRuntime(cmd, true)
			if err != nil {
				return err
			}
			var organizations []api.Organization
			if err := runtime.client.Do("GET", "/organizations", nil, &organizations); err != nil {
				return err
			}
			return printOrganizations(os.Stdout, organizations)
		},
	})

	projectCmd := &cobra.Command{
		Use:   "project",
		Short: "查看项目",
	}
	listProjects := &cobra.Command{
		Use:   "list",
		Short: "列出可访问项目",
		RunE: func(cmd *cobra.Command, args []string) error {
			runtime, err := newRuntime(cmd, true)
			if err != nil {
				return err
			}
			orgID, err := cmd.Flags().GetInt64("org-id")
			if err != nil {
				return err
			}
			var organizations []api.Organization
			if orgID == 0 {
				if err := runtime.client.Do("GET", "/organizations", nil, &organizations); err != nil {
					return err
				}
			} else {
				var detail api.OrganizationDetail
				if err := runtime.client.Do("GET", fmt.Sprintf("/organizations/%d", orgID), nil, &detail); err != nil {
					return err
				}
				detail.Projects = setOrganization(detail.Projects, detail.Organization)
				return printProjects(os.Stdout, detail.Projects)
			}

			var projects []api.Project
			for _, organization := range organizations {
				var detail api.OrganizationDetail
				path := fmt.Sprintf("/organizations/%d", organization.ID)
				if err := runtime.client.Do("GET", path, nil, &detail); err != nil {
					return err
				}
				projects = append(projects, setOrganization(detail.Projects, organization)...)
			}
			return printProjects(os.Stdout, projects)
		},
	}
	listProjects.Flags().Int64("org-id", 0, "仅列出指定组织下的项目")
	projectCmd.AddCommand(listProjects)

	sprintCmd := &cobra.Command{
		Use:   "sprint",
		Short: "查看和创建迭代",
	}
	listSprints := &cobra.Command{
		Use:   "list",
		Short: "列出项目迭代",
		Long:  "列出项目下的迭代。使用 pongcode project list 可查看项目 ID。",
		RunE: func(cmd *cobra.Command, args []string) error {
			runtime, err := newRuntime(cmd, true)
			if err != nil {
				return err
			}
			projectID, err := cmd.Flags().GetInt64("project-id")
			if err != nil {
				return err
			}
			if projectID == 0 {
				projectID = runtime.config.ProjectID
			}
			if projectID == 0 {
				return errors.New("未指定项目。请先执行 pongcode project list 查看项目 ID，或执行 pongcode context use 交互选择")
			}
			var detail api.ProjectDetail
			if err := runtime.client.Do("GET", fmt.Sprintf("/projects/%d", projectID), nil, &detail); err != nil {
				return err
			}
			return printSprints(os.Stdout, detail.Sprints)
		},
	}
	listSprints.Flags().Int64P("project-id", "p", 0, "项目 ID")
	sprintCmd.AddCommand(listSprints, newSprintCreateCommand())

	boardCmd := &cobra.Command{
		Use:   "board",
		Short: "只读查看看板",
	}
	showBoard := &cobra.Command{
		Use:   "show",
		Short: "显示看板泳道",
		RunE: func(cmd *cobra.Command, args []string) error {
			runtime, err := newRuntime(cmd, true)
			if err != nil {
				return err
			}
			projectID, sprintID, err := taskContext(cmd, runtime)
			if err != nil {
				return err
			}
			board, err := loadBoard(runtime, projectID, sprintID)
			if err != nil {
				return err
			}
			return printBoard(os.Stdout, board)
		},
	}
	addTaskContextFlags(showBoard)
	boardCmd.AddCommand(showBoard)

	root.AddCommand(orgCmd, projectCmd, sprintCmd, boardCmd)
}

func newSprintCreateCommand() *cobra.Command {
	create := &cobra.Command{
		Use:   "create",
		Short: "创建项目迭代",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, args []string) error {
			runtime, err := newRuntime(cmd, true)
			if err != nil {
				return err
			}
			projectID, _ := cmd.Flags().GetInt64("project-id")
			if projectID == 0 {
				projectID = runtime.config.ProjectID
			}
			if projectID <= 0 {
				return errors.New("请通过 --project-id 或 context use 指定有效项目")
			}
			name, _ := cmd.Flags().GetString("name")
			name = strings.TrimSpace(name)
			if name == "" {
				return errors.New("必须通过 --name 输入迭代名称")
			}
			body := map[string]string{"name": name}
			for _, field := range []struct {
				flag, key string
				required  bool
			}{
				{"start-date", "start_date", true},
				{"end-date", "end_date", true},
				{"development-deadline", "development_deadline", false},
				{"testing-deadline", "testing_deadline", false},
			} {
				if !field.required && !cmd.Flags().Changed(field.flag) {
					continue
				}
				value, _ := cmd.Flags().GetString(field.flag)
				if _, err := time.Parse(time.DateOnly, value); err != nil {
					return fmt.Errorf("--%s 必须使用有效的 YYYY-MM-DD 日期", field.flag)
				}
				body[field.key] = value
			}
			if body["start_date"] > body["end_date"] {
				return errors.New("开始日期不能晚于结束日期")
			}
			if testing := body["testing_deadline"]; testing != "" && body["development_deadline"] > testing {
				return errors.New("研发截止日期不能晚于测试截止日期")
			}
			var result struct {
				Sprint api.Sprint `json:"sprint"`
			}
			if err := runtime.client.Do("POST", fmt.Sprintf("/projects/%d/sprints", projectID), body, &result); err != nil {
				return err
			}
			sprint := result.Sprint
			if sprint.ID <= 0 || sprint.StartDate != body["start_date"] || sprint.EndDate != body["end_date"] ||
				sprint.DevelopmentDeadline != body["development_deadline"] || sprint.TestingDeadline != body["testing_deadline"] {
				return errors.New("服务端未确认迭代或日期；迭代可能已创建，请先查询，勿直接重试创建")
			}
			fmt.Printf("已创建迭代 %s（ID %d）\n", sprint.Name, sprint.ID)
			return nil
		},
	}
	create.Flags().Int64P("project-id", "p", 0, "项目 ID")
	create.Flags().String("name", "", "迭代名称")
	create.Flags().String("start-date", "", "开始日期（YYYY-MM-DD）")
	create.Flags().String("end-date", "", "结束日期（YYYY-MM-DD）")
	create.Flags().String("development-deadline", "", "研发截止日期（YYYY-MM-DD）")
	create.Flags().String("testing-deadline", "", "测试截止日期（YYYY-MM-DD）")
	return create
}

func setOrganization(projects []api.Project, organization api.Organization) []api.Project {
	for index := range projects {
		projects[index].OrganizationName = organization.Name
	}
	return projects
}

func printOrganizations(file *os.File, organizations []api.Organization) error {
	table := newTable(file)
	fmt.Fprintln(table, "组织ID\t组织名称")
	for _, organization := range organizations {
		fmt.Fprintf(table, "%d\t%s\n", organization.ID, organization.Name)
	}
	return table.Flush()
}

func printProjects(file *os.File, projects []api.Project) error {
	table := newTable(file)
	fmt.Fprintln(table, "项目ID\t项目名称\t组织ID\t组织名称\t团队")
	for _, project := range projects {
		fmt.Fprintf(table, "%d\t%s\t%d\t%s\t%s\n",
			project.ID, project.Name, project.OrganizationID,
			project.OrganizationName, project.TeamName)
	}
	return table.Flush()
}

func printSprints(file *os.File, sprints []api.Sprint) error {
	table := newTable(file)
	fmt.Fprintln(table, "迭代ID\t迭代名称\t状态\t开始日期\t研发截止\t测试截止\t结束日期")
	for _, sprint := range sprints {
		development, testing := sprintDeadlineLabels(sprint)
		fmt.Fprintf(table, "%d\t%s\t%s\t%s\t%s\t%s\t%s\n",
			sprint.ID, sprint.Name, sprint.StatusLabel, sprint.StartDate, development, testing, sprint.EndDate)
	}
	return table.Flush()
}

func printBoard(file *os.File, board *api.Board) error {
	fmt.Printf("组织：%s · 项目：%s · 迭代：%s\n",
		board.Organization.Name, board.Project.Name, board.Sprint.Name)
	development, testing := sprintDeadlineLabels(board.Sprint)
	fmt.Printf("开始：%s → 研发：%s → 测试：%s → 结束：%s\n",
		board.Sprint.StartDate, development, testing, board.Sprint.EndDate)
	fmt.Println()

	table := newTable(file)
	fmt.Fprintln(table, "泳道\t类型\t编号\t标题\t状态\t负责人\t任务分类\t超期提醒")
	today := beijingToday(time.Now())
	for _, swimlane := range board.Swimlanes {
		swimlaneName := "未关联需求"
		if swimlane.Requirement != nil {
			swimlaneName = swimlane.Requirement.Title
		}
		items := append(swimlane.Todo, swimlane.Doing...)
		items = append(items, swimlane.Done...)
		for _, item := range items {
			status := item.BoardStatus
			if status == "" {
				status = item.Status
			}
			classification := ""
			if item.ItemType != "bug" {
				classification = taskTypeLabel(item.TaskType.Name())
			}
			fmt.Fprintf(table, "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n",
				swimlaneName, taskLabel(item), displayCode(item), item.Title,
				statusLabel(status), item.AssigneeName, classification, taskOverdueLabel(item, board.Sprint, today))
		}
	}
	return table.Flush()
}

func displayCode(item api.BoardItem) string {
	if item.ItemCode == "" {
		return "#" + strconv.FormatInt(item.ID, 10)
	}
	return item.ItemCode
}
