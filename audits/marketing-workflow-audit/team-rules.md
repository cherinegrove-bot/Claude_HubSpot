# Marketing Services: team rules for the weekly workflow audit

This file and `Marketing_Master_Rules.xlsx` hold everything specific to Marketing Services. The skill
(`.claude/skills/hubspot-workflow-audit/SKILL.md`) is general and reads them with `--team marketing`.

- **Last updated:** 2026-12-07 (due dates)
- **Edited by:** WLS (Cherine's team). Change this file only when a rule or decision changes.

## Basics

- **Queue:** Marketing Services (ID 13519272, confirmed by Cherine on 2026-10-06).
  - Main tasks are found through the queue.
  - Subtasks are found through their main task.
  - Manual tasks in this queue (e.g. "Marketing Request - ...") are not made by a workflow and are not checked.
- **Start date:** 2026-10-06. Nothing before this date is checked. Never audit backwards.
- **Window:** monthly (Cherine, 2026-11-20). The audit runs on the **5th of each month at 08:00** (Johannesburg) and covers the 5th of the previous month to the 4th of this month (US Eastern days). The review workflows are run on the 5th, so each month's enrollments are checked in the following month's run. (Until 2026-11-20: weekly, Friday to Thursday.)
- **Workflows audited** (confirmed by Cherine, 2026-11-10; Google Ads added 2026-12-07):
  - Standalone Marketing | Monthly Performance Reviews | Marketing Services (UPDATED) (1892197644)
  - Improving | Monthly Performance Reviews | Marketing Services (UPDATED) (1892196753), renamed on 2026-12-04 (was "Improving Monthly Performance Reviews | …")
  - At Risk | Monthly Performance Reviews | Marketing Services (UPDATED) (1892165928), renamed on 2026-12-04 (was "At Risk Monthly Performance Reviews | …")
  - Google Ads (PPC) | Marketing Services (UPDATED) (1892197744)
- **Changes of 2026-12-04 confirmed** (Cherine, 2026-12-07). The master rules file was updated from the live workflows that day. On all three review workflows: renamed (Improving, At Risk), due date 45 → 40 business days, the 45-day delay after each task replaced by "add to list 5466" (the suppression list, rule 12), and "Not Assigned" / any other Portfolio Manager now goes to a random split between Brock Hegr and Sarah Schlosberg instead of an unowned task. Google Ads (PPC) is enrolled by hand too (its monthly schedule was removed).

## Rules

1. **Enrollment is manual.** Since 2026-11-07 the review workflows only enroll companies someone adds by hand (planned, Cherine, 2026-11-10), on the 5th of each month. Google Ads (PPC) is manual too since 2026-12-04.
   - So the audit doesn't work out who *should* have got a review. "Were the tasks created?" checks only the tasks that were made: owner, queue, associations and subtasks.
2. Only **Live** companies get review tasks (Status = Live). A review task on a company that isn't Live is reported.
3. Every **main task** is associated with **exactly one company** and with that company's **Marketing ticket**.
4. **Subtasks must be associated with the company's Marketing ticket** (Marketing Services pipeline 916005534), for all four workflows (Cherine, 2026-12-07). **This is the opposite of CS Ops**, where subtasks must not be linked to a ticket; each team's rule is set in its own file. (Until 2026-12-07 this file said subtasks must not be linked.)
5. Every task the three review workflows create is in the **Marketing Services queue** (13519272). The Google Ads (PPC) task has no queue set: open question W-2, shown in its own section, not as a problem.

### Enrollment checks (because enrollment is manual)

Decided by Cherine on 2026-11-11. Each enrolled company is checked instead of "who should have had it":

6. **Right workflow.** At the time of the task, the company fits the workflow it was put in. These are the conditions the workflows used until 7 November:
   - **Standalone:** Live, PPC Enrolled = Yes, Standalone Services includes Marketing.
   - **Improving:** Live, PPC Enrolled = Yes, Trend to Goal = Improving, Customer Tier Enterprise, Tier 1 or Tier 2 - L1.
   - **At Risk:** Live, PPC Enrolled = Yes, Trend to Goal = At Risk, Customer Tier Enterprise, Tier 1, Tier 2 - L1, Tier 2 - L2 or Tier 3.
   - **Google Ads (PPC):** not checked. Which companies should be enrolled isn't decided yet: open question W-3.
7. **Right owner.** The task's owner is the one the workflow's branches give for the company's Marketing Portfolio Manager. Since 2026-12-04, "Not Assigned" or any other value goes to a random split, so **Brock Hegr or Sarah Schlosberg** is right for those. Google Ads always goes to Mohammad Abudahab.
8. **Right subtasks.**
   - **Reviews:** Google Business Profile, Website Health & Optimization, Website Performance (GA4 & Search Console) and HubSpot Marketing Card, plus Sparefoot (if active) only when SpareFoot (Y/N) = Yes.
   - **Due dates (reviews)** (Cherine, 2026-12-07): each subtask is due **45 business days** after it's created, and the main task **50 business days**, so the main task is due after all its subtasks. A main task due before any of its subtasks, or a subtask not due 45 business days after creation, is reported. Subtask due dates aren't in the settings the API returns, so this is checked from the task records (business days = Monday to Friday, as HubSpot counts them).
   - **Google Ads (PPC):** exactly these 11 (Cherine, 2026-12-07): Account active; conversion tracking set up correctly · Facility-specific ad groups · Search terms reviewed · Ad copy / assets current · Search — Conversion Rate ≥ 15% · Search & PMAX — Cost per Conversion ≤ $35 · Search — Click-Through Rate ≥ 7.5% · Performance Max — Cost per Conversion < $35 · Had a purchase, OR more than 4 calls, in the last month · CAC under 2.5× the average rental rate · Meta / other paid (if run).
9. **Not enrolled twice.** No company gets a review task within 45 days of another review task from any of the three review workflows (Google Ads isn't counted).
10. **Deleted tasks.** Review tasks and subtasks from the three workflows deleted during the window are listed (count, workflow, owner, when). HubSpot doesn't say who deleted them.
11. **Coverage.** Live companies with PPC Enrolled = Yes that have had no review task in the last 45 days are listed in two groups (Cherine, 2026-11-11): those that fit a review workflow today (with which one), and those that fit none (e.g. Trend to Goal On Track), shown for information.
    - Review tasks made before the start date count as a company's last review; they're used only for this date, never audited.
    - Deleted review tasks don't count as a review.
    - A company on the suppression list (rule 12) isn't listed, so the "fits a review workflow" group is exactly the companies that should have got the task and didn't.
12. **Suppression list** (Cherine, 2026-12-07). Since 2026-12-04 there's no delay after the task: the workflow adds the company to list 5466 "Marketing Services Tasks | Monthly Performance Review | Workflow Suppression list". The page lists the companies on it now, with when each was added and its latest review task (workflow, date). They're left out of the coverage list (rule 11).
13. **In the 45-day wait** (Cherine, 2026-11-11; **no longer applies** since the delays were removed on 2026-12-04, kept for reference). Every path ends with a 45-day delay after the task, and HubSpot won't enroll a company again until it's out. The page lists, per workflow, every company in the wait now: the date it got the task (the action just above the delay), when the wait ends, and whether the task is open, completed or deleted. Labelled INFERENCE: HubSpot's API doesn't show enrollments, so this is worked out from the tasks.
    - A deleted task no longer shows its company. It's matched to a company only when that's unambiguous: same run and owner, and exactly as many companies that fitted the workflow then, weren't already in its wait and got no other task from that run. Otherwise it's shown as "not matched". Deleted tasks made before the start date are never matched.
    - A company can be in two workflows' waits at once (e.g. Improving on 5 October, At Risk on 5 November).
    - The fetch reads the team's tasks and deleted tasks from the 90 days before the window, so a run can tell who was already in a wait.
    - **Calendar** (Cherine, 2026-11-11): the day each workflow's wait ends is marked in its own colour, with the number of facilities: At Risk purple, Improving teal, Standalone magenta. Clicking the day lists the facilities.

## Task types

The three workflows create the same task title. Each workflow counts as its own task type, told apart by the workflow that made the task.

| # | Task type | Made by (workflow ID) | When | Who should get it (from the workflow settings) |
|---|---|---|---|---|
| 1 | Standalone Marketing review | 1892197644 | Manual enrollment (the 5th) | The company's Marketing Portfolio Manager (Brock Hegr, Sarah Schlosberg or Mohammad Abudahab); "Not Assigned" or other: Brock or Sarah at random |
| 2 | Improving review | 1892196753 | Manual enrollment (the 5th) | Same as above |
| 3 | At Risk review | 1892165928 | Manual enrollment (the 5th) | Same as above |
| 4 | Google Ads (PPC) check | 1892197744 | Manual enrollment | Mohammad Abudahab |

- **Review task:** "Marketing Performance Review", due 50 business days after creation at 08:00 (since 2026-12-07; 40 from 2026-12-04, 45 before), in queue 13519272. Its subtasks are due 45 business days after creation, so the main task is due last.
- **Google Ads task:** "Marketing Performance Review Checklist - Google Ads (PPC) Check", due 20 business days after creation at 08:00, no queue (W-2), with 11 checklist subtasks (rule 8).
- **Subtasks seen in the records** (not in the workflow settings the API returns): Google Business Profile, Website Health & Optimization, Website Performance (GA4 & Search Console), HubSpot Marketing Card, Sparefoot (if active).

## Decisions so far

- **Manual enrollment** is planned (Cherine, 2026-11-10). Only created tasks are checked (rule 1).
- **Company scope:** Live only (Cherine, 2026-11-10). PPC Enrolled is not part of the scope.
- **Ticket association:** main tasks need both the company and its Marketing ticket (Cherine, 2026-11-10). Subtasks need the Marketing ticket too (Cherine, 2026-12-07; rule 4).
- **Due dates changed on 2026-12-07** (Cherine, 2026-12-07): the main review task is now due 50 business days after creation (was 40) in all three review workflows, so it's due after its subtasks (45). Planned; the master rules file was updated that day.
- **Task types:** one per workflow (Cherine, 2026-11-10).
- **demo Facility** (44541671248) is left out, as for CS Ops (Cherine, 2026-11-10).
- **Wrong company** (Question 2):
  - A main task with **no company** is flagged, VERIFIED (records).
  - A main task with **more than one company** is flagged, VERIFIED (records).
  - A main task linked to a company that **isn't Live** is flagged, INFERENCE.

- **Rules are judged as they were when the task was made** (Cherine, 2026-12-07). A task made before a rule applied is shown under "Made under earlier settings" on the page, not as a problem (setting `rule_dates`):
  - Subtasks must be linked to the Marketing ticket (rule 4): from **2026-12-04**, the day the workflows were changed. Before that the rule was that they must not be linked.
  - Google Ads' 11 checklist subtasks (rule 8): from **2026-12-04**. Google Ads tasks made on 5 November had a 12th subtask, "PPC budget in line with suggested budget — recommend if not".

## Waiting on Cherine

Report these once per run, in their own section, not as new problems every week.

| Item | Question | Asked |
|---|---|---|
| W-2 | **Should the Google Ads (PPC) task be in the Marketing Services queue?** Its Create task action has no queue, so its tasks (91 on 4 December) aren't in any queue. Not decided yet (Cherine, 2026-12-07); its tasks outside the queue are listed under this item, not as problems. | 2026-12-07 |
| W-3 | **Which companies should be enrolled in Google Ads (PPC)?** It's enrolled by hand, so there's nothing in the settings to check against. Not decided yet (Cherine, 2026-12-07); the "right workflow" check is skipped for Google Ads until then. | 2026-12-07 |
| W-1 | **Were the 6 November deletions planned?** 192 tasks from the 5 November run were deleted on 6 November, 20:24 to 20:28 UTC: 34 review tasks (At Risk 21, Improving 13; Brock Hegr 24, Sarah Schlosberg 10) and 158 subtasks. Deleted tasks from that day are listed under this item, not as new problems. Found on 2026-11-11 (VERIFIED, records): every task from that run that had an owner was deleted, and the 8 kept are all unowned; none had been started; 15 of the 34 were marked Completed by Ilse Modene in HubSpot 5 to 15 seconds before deletion, the other 19 were deleted with no change first (who deleted them needs HubSpot's audit log, which the token can't read); none were replaced by another review task; 14 of the facilities already had an open review task from 5 October in the other workflow. The facilities stay in the 45-day wait until 20 December. Being asked to Cherine. | 2026-11-10 |

## Changes not yet confirmed

None. The master rules file is built from the live workflows of 2026-11-10 (revisions 21, 53 and 96).

## Known issues

None yet.

## Excluded companies

These companies are left out of every audit.

| Company ID | Name | Reason | Added |
|---|---|---|---|
| 44541671248 | demo Facility | demo facility | 2026-11-10 |

## HubSpot portal

Portal ID **45059701**. The weekly page uses it for the links that open workflows, companies and tasks in HubSpot.

## Queue names

HubSpot's API can't return queue names, only their IDs. These were confirmed by WLS in HubSpot:

| Queue ID | Name | Confirmed |
|---|---|---|
| 13519272 | Marketing Services | 2026-10-06 |

## Page colours

The weekly HTML page uses the WLS brand colours, as for CS Ops (Cherine, 2026-11-10):

| Colour | Hex | Used for |
|---|---|---|
| Navy | `#00173C` | Title bar and headings |
| Grey | `#646F79` | Table headers and labels |
| Red | `#E62222` | Problems only |
| White | `#FFFFFF` | Cards and tables |
| Light grey | `#F7F9FA` | Page background |

## Settings for the scripts

The scripts read this block. Keep it in step with the text above.
- `title` is a pattern matched against the task title, ignoring case and spacing.
- `company_scope` uses HubSpot's internal values.

```json
{
  "team": "marketing",
  "team_name": "Marketing Services",
  "decision_owner": "Cherine",
  "portal_id": "45059701",
  "page_colours": {
    "navy": "#00173C",
    "grey": "#646F79",
    "red": "#E62222",
    "white": "#FFFFFF",
    "background": "#F7F9FA"
  },
  "master_rules_file": "Marketing_Master_Rules.xlsx",
  "queue_name": "Marketing Services",
  "queue_ids": [
    "13519272"
  ],
  "start_date": "2026-10-06",
  "window": {
    "monthly_on": 5
  },
  "tier_property": "customer_tier",
  "tiers": [
    "Enterprise",
    "TIER 1",
    "TIER 2",
    "Tier 2 - L2",
    "TIER 3"
  ],
  "company_scope": {
    "description": "Live",
    "filters": [
      {
        "property": "live",
        "operator": "IS_ANY_OF",
        "values": [
          "Yes"
        ]
      }
    ]
  },
  "excluded_companies": [
    {
      "id": "44541671248",
      "name": "demo Facility",
      "reason": "demo facility",
      "added": "2026-11-10"
    }
  ],
  "links": {
    "main_task_company": true,
    "main_task_ticket": true,
    "subtask_ticket_forbidden": false,
    "subtask_ticket_required": true,
    "subtask_ticket_pipeline": "916005534",
    "subtask_ticket_label": "Marketing ticket"
  },
  "task_types": [
    {
      "name": "Standalone Marketing review",
      "workflows": [
        "1892197644"
      ],
      "title": "^marketing performance review$"
    },
    {
      "name": "Improving review",
      "workflows": [
        "1892196753"
      ],
      "title": "^marketing performance review$"
    },
    {
      "name": "At Risk review",
      "workflows": [
        "1892165928"
      ],
      "title": "^marketing performance review$"
    },
    {
      "name": "Google Ads (PPC) check",
      "workflows": [
        "1892197744"
      ],
      "title": "google ads \\(ppc\\) check"
    }
  ],
  "no_task_workflows": [],
  "expected_off": [],
  "not_readable": [],
  "branch_reasons": [],
  "waiting_on": [
    {
      "id": "W-2",
      "title": "Google Ads (PPC) task queue",
      "asked": "2026-12-07",
      "detail": "The Google Ads (PPC) Create task action has no queue, so its tasks aren't in Marketing Services (91 on 4 December). Cherine isn't sure yet whether they should be.",
      "question": "Should the Google Ads (PPC) task be in the Marketing Services queue?",
      "workflows": [
        "1892197744"
      ],
      "fold_kinds": [
        "not_in_queue"
      ]
    },
    {
      "id": "W-3",
      "title": "Who should be enrolled in Google Ads (PPC)",
      "asked": "2026-12-07",
      "detail": "Google Ads (PPC) is enrolled by hand, so its settings don't say which companies should get it. The 'right workflow' check is skipped for it until this is decided.",
      "question": "Which companies should be enrolled in Google Ads (PPC)?",
      "workflows": [
        "1892197744"
      ]
    },
    {
      "id": "W-1",
      "title": "Review tasks deleted on 6 November",
      "asked": "2026-11-10",
      "detail": "On 6 November between 20:24 and 20:28 UTC, 192 tasks from the 5 November run were deleted: 34 Marketing Performance Review tasks (At Risk 21, Improving 13; Brock Hegr 24, Sarah Schlosberg 10) and 158 subtasks. HubSpot doesn't say who deleted them or why. The workflows were switched to manual enrollment the next day. Found on 2026-11-11: every task from that run that had an owner was deleted (the 8 kept are unowned); none had been started; 15 were marked Completed by Ilse Modene seconds before deletion, the other 19 were deleted with no change first; none were replaced; 14 of the facilities already had an open review task from 5 October in the other workflow. Who deleted them needs HubSpot's audit log.",
      "question": "Were the 6 November deletions planned?",
      "workflows": [
        "1892196753",
        "1892165928"
      ],
      "deleted_on": [
        "2026-11-06"
      ]
    }
  ],
  "known_issues": [],
  "queue_names": {
    "13519272": {
      "name": "Marketing Services",
      "label": "Marketing Services",
      "confirmed": "2026-10-06"
    }
  },
  "known_queue_moves": [],
  "manual_checks": {
    "task_types": [
      "Standalone Marketing review",
      "Improving review",
      "At Risk review",
      "Google Ads (PPC) check"
    ],
    "fit": {
      "1892197644": {
        "short": "Standalone",
        "description": "Live, PPC Enrolled Yes, Standalone Services includes Marketing",
        "filters": [
          {
            "property": "live",
            "operator": "IS_ANY_OF",
            "values": [
              "Yes"
            ]
          },
          {
            "property": "ppc_ads__yes_no_",
            "operator": "IS_ANY_OF",
            "values": [
              "true"
            ]
          },
          {
            "property": "standalone_services",
            "operator": "IS_ANY_OF",
            "values": [
              "Marketing"
            ]
          }
        ]
      },
      "1892196753": {
        "short": "Improving",
        "description": "Live, PPC Enrolled Yes, Trend to Goal Improving, Tier Enterprise, Tier 1 or Tier 2 - L1",
        "filters": [
          {
            "property": "live",
            "operator": "IS_ANY_OF",
            "values": [
              "Yes"
            ]
          },
          {
            "property": "ppc_ads__yes_no_",
            "operator": "IS_ANY_OF",
            "values": [
              "true"
            ]
          },
          {
            "property": "trend_to_goal_",
            "operator": "IS_ANY_OF",
            "values": [
              "Improving"
            ]
          },
          {
            "property": "customer_tier",
            "operator": "IS_ANY_OF",
            "values": [
              "Enterprise",
              "TIER 1",
              "TIER 2"
            ]
          }
        ]
      },
      "1892165928": {
        "short": "At Risk",
        "description": "Live, PPC Enrolled Yes, Trend to Goal At Risk, Tier Enterprise, Tier 1, Tier 2 - L1, Tier 2 - L2 or Tier 3",
        "filters": [
          {
            "property": "live",
            "operator": "IS_ANY_OF",
            "values": [
              "Yes"
            ]
          },
          {
            "property": "ppc_ads__yes_no_",
            "operator": "IS_ANY_OF",
            "values": [
              "true"
            ]
          },
          {
            "property": "trend_to_goal_",
            "operator": "IS_ANY_OF",
            "values": [
              "At Risk"
            ]
          },
          {
            "property": "customer_tier",
            "operator": "IS_ANY_OF",
            "values": [
              "Enterprise",
              "TIER 1",
              "TIER 2",
              "Tier 2 - L2",
              "TIER 3"
            ]
          }
        ]
      }
    },
    "owner": true,
    "subtasks": {
      "by_type": {
        "Standalone Marketing review": {
          "required": [
            "Google Business Profile",
            "Website Health & Optimization",
            "Website Performance (GA4 & Search Console)",
            "HubSpot Marketing Card"
          ],
          "conditional": [
            {
              "title": "Sparefoot (if active)",
              "property": "sparefoot__y_n_",
              "values": [
                "true"
              ]
            }
          ],
          "subtask_due_business_days": 45,
          "main_due_after_subtasks": true
        },
        "Improving review": {
          "required": [
            "Google Business Profile",
            "Website Health & Optimization",
            "Website Performance (GA4 & Search Console)",
            "HubSpot Marketing Card"
          ],
          "conditional": [
            {
              "title": "Sparefoot (if active)",
              "property": "sparefoot__y_n_",
              "values": [
                "true"
              ]
            }
          ],
          "subtask_due_business_days": 45,
          "main_due_after_subtasks": true
        },
        "At Risk review": {
          "required": [
            "Google Business Profile",
            "Website Health & Optimization",
            "Website Performance (GA4 & Search Console)",
            "HubSpot Marketing Card"
          ],
          "conditional": [
            {
              "title": "Sparefoot (if active)",
              "property": "sparefoot__y_n_",
              "values": [
                "true"
              ]
            }
          ],
          "subtask_due_business_days": 45,
          "main_due_after_subtasks": true
        },
        "Google Ads (PPC) check": {
          "required": [
            "Account active; conversion tracking set up correctly (check \"no recent conversions\").",
            "Ad copy / assets current; promos match website; geo tight; landing page connected.",
            "CAC under 2.5× the average rental rate.",
            "Facility-specific ad groups (not a generic catch-all).",
            "Had a purchase, OR more than 4 calls, in the last month.",
            "Meta / other paid (if run): same spend-vs-budget & conversion checks.",
            "Performance Max — Cost per Conversion < $35.",
            "Search & PMAX — Cost per Conversion ≤ $35.",
            "Search terms reviewed — add high-intent terms, add negatives.",
            "Search — Click-Through Rate ≥ 7.5%.",
            "Search — Conversion Rate ≥ 15%."
          ]
        }
      }
    },
    "duplicate_days": 45,
    "deleted": true,
    "coverage": {
      "days": 45,
      "description": "Live, PPC Enrolled Yes",
      "filters": [
        {
          "property": "live",
          "operator": "IS_ANY_OF",
          "values": [
            "Yes"
          ]
        },
        {
          "property": "ppc_ads__yes_no_",
          "operator": "IS_ANY_OF",
          "values": [
            "true"
          ]
        }
      ],
      "task_types": [
        "Standalone Marketing review",
        "Improving review",
        "At Risk review"
      ]
    },
    "wait_days": 90,
    "duplicate_types": [
      "Standalone Marketing review",
      "Improving review",
      "At Risk review"
    ],
    "suppression_list": {
      "list_id": "5466",
      "name": "Marketing Services Tasks | Monthly Performance Review | Workflow Suppression list",
      "task_types": [
        "Standalone Marketing review",
        "Improving review",
        "At Risk review"
      ]
    }
  },
  "manual_tasks_not_checked": true,
  "old_workflow_names": {
    "Improving Monthly Performance Reviews | Marketing Services (UPDATED)": [
      "1892196753"
    ],
    "At Risk Monthly Performance Reviews | Marketing Services (UPDATED)": [
      "1892165928"
    ]
  },
  "rule_dates": {
    "subtask_no_ticket": "2026-12-04",
    "subtasks:Google Ads (PPC) check": "2026-12-04"
  }
}
```
