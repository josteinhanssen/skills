// `agenda.py view` at Wed 2 Dec 2026, 10:40 in Oslo, from an agenda made through the CLI with made-up names.
// make_fixture.py makes it; run that again when the view's shape changes.
import type { View } from '../types'

export const VIEW: View = {
  "now": "2026-12-02T10:40:00+01:00",
  "assistant": {
    "session": "assistant-1",
    "up": true,
    "seenAt": "2026-12-02T10:34:00+01:00"
  },
  "next": {
    "id": "9",
    "kind": "event",
    "title": "Design review: report builder",
    "origin": "calendar",
    "status": "open",
    "createdAt": "2026-12-02T08:00:00+01:00",
    "updatedAt": "2026-12-02T08:00:00+01:00",
    "sources": [
      {
        "source": "calendar",
        "ref": "evt-review",
        "link": "https://calendar.example/evt/1"
      }
    ],
    "start": "2026-12-02T11:00:00+01:00",
    "end": "2026-12-02T12:00:00+01:00"
  },
  "sections": [
    {
      "name": "overdue",
      "items": [
        {
          "id": "1",
          "kind": "todo",
          "title": "Renew the TLS certificate for staging",
          "origin": "user",
          "status": "open",
          "createdAt": "2026-11-30T09:00:00+01:00",
          "updatedAt": "2026-11-30T09:00:00+01:00",
          "sources": [],
          "due": "2026-12-01"
        }
      ]
    },
    {
      "name": "today",
      "items": [
        {
          "id": "12",
          "kind": "todo",
          "title": "OPS-142: live test orders for Contoso",
          "origin": "linear",
          "status": "open",
          "createdAt": "2026-12-02T08:05:00+01:00",
          "updatedAt": "2026-12-02T08:05:00+01:00",
          "sources": [
            {
              "source": "linear",
              "ref": "OPS-142",
              "link": "https://linear.example/OPS-142"
            }
          ],
          "due": "2026-12-02"
        },
        {
          "id": "9",
          "kind": "event",
          "title": "Design review: report builder",
          "origin": "calendar",
          "status": "open",
          "createdAt": "2026-12-02T08:00:00+01:00",
          "updatedAt": "2026-12-02T08:00:00+01:00",
          "sources": [
            {
              "source": "calendar",
              "ref": "evt-review",
              "link": "https://calendar.example/evt/1"
            }
          ],
          "start": "2026-12-02T11:00:00+01:00",
          "end": "2026-12-02T12:00:00+01:00"
        },
        {
          "id": "7",
          "kind": "event",
          "title": "1:1 with Ola",
          "origin": "user",
          "status": "open",
          "createdAt": "2026-12-01T12:00:00+01:00",
          "updatedAt": "2026-12-01T12:00:00+01:00",
          "sources": [],
          "remind": "2026-12-02T13:55:00+01:00",
          "start": "2026-12-02T14:00:00+01:00",
          "end": "2026-12-02T14:30:00+01:00"
        },
        {
          "id": "11",
          "kind": "todo",
          "title": "Reply to Kari about the vendor allowlist",
          "origin": "slack",
          "status": "open",
          "createdAt": "2026-12-02T09:30:00+01:00",
          "updatedAt": "2026-12-02T09:30:00+01:00",
          "sources": [
            {
              "source": "slack",
              "ref": "C01/1.1",
              "link": "https://slack.example/archives/C01/p1"
            }
          ],
          "due": "2026-12-02T15:00:00+01:00"
        }
      ]
    },
    {
      "name": "sessions",
      "items": [
        {
          "id": "14",
          "kind": "todo",
          "title": "Orion readiness waits for you (input needed)",
          "origin": "session",
          "status": "open",
          "createdAt": "2026-12-02T10:20:00+01:00",
          "updatedAt": "2026-12-02T10:20:00+01:00",
          "sources": [
            {
              "source": "session",
              "ref": "sess-1@1"
            }
          ]
        },
        {
          "id": "15",
          "kind": "todo",
          "title": "Goal orion-ready: PDF or JSON for the web export?",
          "origin": "goal",
          "status": "open",
          "createdAt": "2026-12-02T10:25:00+01:00",
          "updatedAt": "2026-12-02T10:25:00+01:00",
          "sources": [
            {
              "source": "goal",
              "ref": "orion-ready/Q4@x"
            }
          ]
        }
      ]
    },
    {
      "name": "asks",
      "items": [
        {
          "id": "13",
          "kind": "todo",
          "title": "Answer Nina on when the import can be tested",
          "origin": "slack",
          "status": "open",
          "createdAt": "2026-12-02T10:05:00+01:00",
          "updatedAt": "2026-12-02T10:05:00+01:00",
          "sources": [
            {
              "source": "slack",
              "ref": "D02/2.2",
              "link": "https://slack.example/archives/D02/p2"
            }
          ]
        }
      ]
    },
    {
      "name": "waiting",
      "items": [
        {
          "id": "6",
          "kind": "waiting",
          "title": "Ola: review of the allowlist PR",
          "origin": "user",
          "status": "open",
          "createdAt": "2026-12-01T11:00:00+01:00",
          "updatedAt": "2026-12-01T11:00:00+01:00",
          "sources": [],
          "due": "2026-12-04"
        },
        {
          "id": "16",
          "kind": "waiting",
          "title": "Northwind: answers to the consolidated follow-up",
          "origin": "mail",
          "status": "open",
          "createdAt": "2026-12-01T15:00:00+01:00",
          "updatedAt": "2026-12-01T15:00:00+01:00",
          "sources": [
            {
              "source": "mail",
              "ref": "msg-77",
              "link": "https://mail.example/77"
            }
          ]
        }
      ]
    },
    {
      "name": "headsUps",
      "items": [
        {
          "id": "19",
          "kind": "heads-up",
          "title": "Deploy freeze on test from Friday 16:00",
          "origin": "user",
          "status": "open",
          "createdAt": "2026-12-02T09:40:00+01:00",
          "updatedAt": "2026-12-02T09:40:00+01:00",
          "sources": []
        },
        {
          "id": "18",
          "kind": "heads-up",
          "title": "The vendor deprecates order replace in API v3 next quarter",
          "origin": "mail",
          "status": "open",
          "createdAt": "2026-12-02T09:10:00+01:00",
          "updatedAt": "2026-12-02T09:10:00+01:00",
          "sources": [
            {
              "source": "mail",
              "ref": "msg-81",
              "link": "https://mail.example/81"
            }
          ]
        },
        {
          "id": "17",
          "kind": "heads-up",
          "title": "The support desk moved to the new SSO",
          "origin": "slack",
          "status": "open",
          "createdAt": "2026-12-02T09:00:00+01:00",
          "updatedAt": "2026-12-02T09:00:00+01:00",
          "sources": [
            {
              "source": "slack",
              "ref": "C03/3.3",
              "link": "https://slack.example/archives/C03/p3"
            }
          ]
        }
      ]
    },
    {
      "name": "upcoming",
      "items": [
        {
          "id": "10",
          "kind": "event",
          "title": "Orion sync",
          "origin": "calendar",
          "status": "open",
          "createdAt": "2026-12-02T08:00:00+01:00",
          "updatedAt": "2026-12-02T08:00:00+01:00",
          "sources": [
            {
              "source": "calendar",
              "ref": "evt-orion",
              "link": "https://calendar.example/evt/2"
            }
          ],
          "start": "2026-12-03T10:00:00+01:00",
          "end": "2026-12-03T10:30:00+01:00"
        },
        {
          "id": "20",
          "kind": "todo",
          "title": "Send the December invoice summary",
          "origin": "user",
          "status": "open",
          "createdAt": "2026-12-02T10:00:00+01:00",
          "updatedAt": "2026-12-02T10:00:00+01:00",
          "sources": [],
          "due": "2026-12-07"
        }
      ]
    }
  ],
  "counts": {
    "overdue": 1,
    "today": 4,
    "sessions": 2,
    "asks": 1,
    "waiting": 2,
    "headsUps": 3,
    "upcoming": 2,
    "snoozed": 1
  },
  "snoozed": [
    {
      "id": "2",
      "kind": "todo",
      "title": "Book travel for the customer demo",
      "origin": "user",
      "status": "open",
      "createdAt": "2026-12-01T09:00:00+01:00",
      "updatedAt": "2026-12-02T10:35:00+01:00",
      "sources": [],
      "snoozedUntil": "2026-12-03T08:00:00+01:00"
    }
  ],
  "notes": [
    {
      "id": "4",
      "kind": "note",
      "title": "Ask Erik how the test environment seeds its data",
      "origin": "user",
      "status": "open",
      "createdAt": "2026-12-02T08:10:00+01:00",
      "updatedAt": "2026-12-02T08:10:00+01:00",
      "sources": []
    },
    {
      "id": "3",
      "kind": "note",
      "title": "Band idea: count down to the next meeting",
      "origin": "user",
      "status": "open",
      "createdAt": "2026-12-01T16:00:00+01:00",
      "updatedAt": "2026-12-01T16:00:00+01:00",
      "sources": [],
      "text": "before the demo on Thursday"
    }
  ],
  "links": [
    {
      "id": "5",
      "kind": "link",
      "title": "Orion readiness checklist",
      "origin": "user",
      "status": "open",
      "createdAt": "2026-12-01T10:00:00+01:00",
      "updatedAt": "2026-12-01T10:00:00+01:00",
      "sources": [],
      "url": "https://docs.example/orion"
    }
  ],
  "watch": [],
  "sources": {
    "slack": {
      "ok": true,
      "checkedAt": "2026-12-02T10:38:00+01:00",
      "readUpTo": "2026-12-02T10:37:00+01:00",
      "failures": 0
    },
    "linear": {
      "ok": false,
      "checkedAt": "2026-12-02T10:38:00+01:00",
      "error": "rate limited by Linear; trying again next sweep",
      "failures": 1
    }
  },
  "failing": [
    "linear"
  ],
  "log": [
    {
      "at": "2026-12-02T10:35:00+01:00",
      "id": "2",
      "title": "Book travel for the customer demo",
      "what": "snoozed until 2026-12-03T08:00:00+01:00"
    },
    {
      "at": "2026-12-02T10:30:00+01:00",
      "id": "21",
      "title": "Order the new badge",
      "what": "done"
    },
    {
      "at": "2026-12-02T08:30:00+01:00",
      "id": "21",
      "title": "Order the new badge",
      "what": "added"
    },
    {
      "at": "2026-12-02T10:00:00+01:00",
      "id": "20",
      "title": "Send the December invoice summary",
      "what": "added"
    },
    {
      "at": "2026-12-02T09:40:00+01:00",
      "id": "19",
      "title": "Deploy freeze on test from Friday 16:00",
      "what": "added"
    },
    {
      "at": "2026-12-02T09:10:00+01:00",
      "id": "18",
      "title": "The vendor deprecates order replace in API v3 next quarter",
      "what": "added"
    },
    {
      "at": "2026-12-02T09:00:00+01:00",
      "id": "17",
      "title": "The support desk moved to the new SSO",
      "what": "added"
    },
    {
      "at": "2026-12-01T15:00:00+01:00",
      "id": "16",
      "title": "Northwind: answers to the consolidated follow-up",
      "what": "added"
    },
    {
      "at": "2026-12-02T10:25:00+01:00",
      "id": "15",
      "title": "Goal orion-ready: PDF or JSON for the web export?",
      "what": "added"
    },
    {
      "at": "2026-12-02T10:20:00+01:00",
      "id": "14",
      "title": "Orion readiness waits for you (input needed)",
      "what": "added"
    },
    {
      "at": "2026-12-02T10:05:00+01:00",
      "id": "13",
      "title": "Answer Nina on when the import can be tested",
      "what": "added"
    },
    {
      "at": "2026-12-02T08:05:00+01:00",
      "id": "12",
      "title": "OPS-142: live test orders for Contoso",
      "what": "added"
    },
    {
      "at": "2026-12-02T09:30:00+01:00",
      "id": "11",
      "title": "Reply to Kari about the vendor allowlist",
      "what": "added"
    },
    {
      "at": "2026-12-02T08:00:00+01:00",
      "id": "10",
      "title": "Orion sync",
      "what": "added"
    },
    {
      "at": "2026-12-02T08:00:00+01:00",
      "id": "9",
      "title": "Design review: report builder",
      "what": "added"
    },
    {
      "at": "2026-12-01T12:00:00+01:00",
      "id": "8",
      "title": "Standup",
      "what": "added"
    },
    {
      "at": "2026-12-01T12:00:00+01:00",
      "id": "7",
      "title": "1:1 with Ola",
      "what": "added"
    },
    {
      "at": "2026-12-01T11:00:00+01:00",
      "id": "6",
      "title": "Ola: review of the allowlist PR",
      "what": "added"
    },
    {
      "at": "2026-12-01T10:00:00+01:00",
      "id": "5",
      "title": "Orion readiness checklist",
      "what": "added"
    },
    {
      "at": "2026-12-02T08:10:00+01:00",
      "id": "4",
      "title": "Ask Erik how the test environment seeds its data",
      "what": "added"
    }
  ],
  "calendar": {
    "from": "2026-11-01",
    "to": "2027-01-31",
    "holidays": {
      "2026-12-25": "Christmas Day",
      "2026-12-26": "Boxing Day",
      "2027-01-01": "New Year's Day"
    },
    "daysOff": [
      "2026-12-21",
      "2026-12-22",
      "2026-12-23"
    ],
    "hours": "working",
    "events": [
      {
        "id": "8",
        "title": "Standup",
        "start": "2026-12-02T09:00:00+01:00",
        "end": "2026-12-02T09:15:00+01:00",
        "calendars": []
      },
      {
        "id": "9",
        "title": "Design review: report builder",
        "start": "2026-12-02T11:00:00+01:00",
        "end": "2026-12-02T12:00:00+01:00",
        "calendars": []
      },
      {
        "id": "7",
        "title": "1:1 with Ola",
        "start": "2026-12-02T14:00:00+01:00",
        "end": "2026-12-02T14:30:00+01:00",
        "calendars": []
      },
      {
        "id": "10",
        "title": "Orion sync",
        "start": "2026-12-03T10:00:00+01:00",
        "end": "2026-12-03T10:30:00+01:00",
        "calendars": []
      }
    ]
  },
  "work": {
    "goals": [
      {
        "slug": "orion-ready",
        "statement": "Get Orion production ready",
        "state": "waits",
        "session": {
          "name": "Orion readiness",
          "link": "https://claude.ai/code/session_01ORION"
        }
      }
    ],
    "sessions": [
      {
        "name": "Orion readiness",
        "repository": "/home/user/Dev/orion",
        "status": "waiting",
        "link": "https://claude.ai/code/session_01ORION"
      },
      {
        "name": "Polaris release notes",
        "repository": "/home/user/Dev/polaris",
        "status": "busy",
        "link": null
      }
    ],
    "idle": 1
  },
  "homes": {
    "goal:orion-ready": {
      "name": "Orion readiness",
      "link": "https://claude.ai/code/session_01ORION"
    },
    "session:sess-1": {
      "name": "Orion readiness",
      "link": "https://claude.ai/code/session_01ORION"
    },
    "session:sess-2": {
      "name": "Polaris release notes",
      "link": null
    },
    "session:sess-3": {
      "name": "Spike on the importer",
      "link": null
    }
  },
  "spend": {
    "percent": null,
    "cap": 3,
    "at": null
  }
}
