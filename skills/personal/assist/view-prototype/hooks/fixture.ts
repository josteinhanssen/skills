// PROTOTYPE fixture: `agenda.py view` at Wed 2 Dec 10:40, from a throwaway agenda filled through the real script.
import type { View } from '../types'

export const FIXTURE: View = {
 "now": "2026-12-02T10:40:00+01:00",
 "assistant": {
  "session": "assistant-proto",
  "up": true,
  "seenAt": "2026-12-02T10:34:00+01:00"
 },
 "next": {
  "id": "10",
  "kind": "event",
  "title": "Design review: report builder",
  "origin": "calendar",
  "status": "open",
  "createdAt": "2026-12-02T10:30:00+01:00",
  "updatedAt": "2026-12-02T10:30:00+01:00",
  "sources": [
   {
    "source": "calendar",
    "ref": "evt-review",
    "link": "https://outlook.example/evt/2"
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
     "createdAt": "2026-12-02T08:00:00+01:00",
     "updatedAt": "2026-12-02T08:00:00+01:00",
     "sources": [],
     "due": "2026-12-01"
    }
   ]
  },
  {
   "name": "today",
   "items": [
    {
     "id": "13",
     "kind": "todo",
     "title": "OPS-142: live test orders for Contoso",
     "origin": "linear",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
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
     "id": "10",
     "kind": "event",
     "title": "Design review: report builder",
     "origin": "calendar",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "calendar",
       "ref": "evt-review",
       "link": "https://outlook.example/evt/2"
      }
     ],
     "start": "2026-12-02T11:00:00+01:00",
     "end": "2026-12-02T12:00:00+01:00"
    },
    {
     "id": "8",
     "kind": "event",
     "title": "1:1 with Ola",
     "origin": "user",
     "status": "open",
     "createdAt": "2026-12-02T08:00:00+01:00",
     "updatedAt": "2026-12-02T08:00:00+01:00",
     "sources": [],
     "remind": "2026-12-02T13:55:00+01:00",
     "start": "2026-12-02T14:00:00+01:00",
     "end": "2026-12-02T14:30:00+01:00"
    },
    {
     "id": "12",
     "kind": "todo",
     "title": "Reply to Kari about the vendor allowlist",
     "origin": "slack",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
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
     "id": "15",
     "kind": "todo",
     "title": "Orion readiness waits for you (input needed)",
     "origin": "session",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "session",
       "ref": "sess-1@1"
      }
     ]
    },
    {
     "id": "16",
     "kind": "todo",
     "title": "Goal orion-ready: PDF or JSON for the web export?",
     "origin": "goal",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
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
     "id": "14",
     "kind": "todo",
     "title": "Answer Nina on when the import can be tested",
     "origin": "slack",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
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
     "id": "7",
     "kind": "waiting",
     "title": "Ola: review of the allowlist PR",
     "origin": "user",
     "status": "open",
     "createdAt": "2026-12-02T08:00:00+01:00",
     "updatedAt": "2026-12-02T08:00:00+01:00",
     "sources": [],
     "due": "2026-12-04"
    },
    {
     "id": "17",
     "kind": "waiting",
     "title": "Northwind: answers to the consolidated follow-up",
     "origin": "mail",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "mail",
       "ref": "msg-77",
       "link": "https://outlook.example/mail/77"
      }
     ]
    }
   ]
  },
  {
   "name": "headsUps",
   "items": [
    {
     "id": "20",
     "kind": "heads-up",
     "title": "The support desk moved to the new SSO",
     "origin": "slack",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "slack",
       "ref": "C04/4.4",
       "link": "https://slack.example/archives/C04/p4"
      }
     ]
    },
    {
     "id": "19",
     "kind": "heads-up",
     "title": "The vendor deprecates order replace in API v3 next quarter",
     "origin": "mail",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "mail",
       "ref": "msg-81",
       "link": "https://outlook.example/mail/81"
      }
     ]
    },
    {
     "id": "18",
     "kind": "heads-up",
     "title": "Deploy freeze on test from Friday 16:00",
     "origin": "slack",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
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
     "id": "11",
     "kind": "event",
     "title": "Orion sync",
     "origin": "calendar",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "calendar",
       "ref": "evt-orion",
       "link": "https://outlook.example/evt/3"
      }
     ],
     "start": "2026-12-03T10:00:00+01:00",
     "end": "2026-12-03T10:30:00+01:00"
    },
    {
     "id": "21",
     "kind": "todo",
     "title": "Send the December invoice summary",
     "origin": "mail",
     "status": "open",
     "createdAt": "2026-12-02T10:30:00+01:00",
     "updatedAt": "2026-12-02T10:30:00+01:00",
     "sources": [
      {
       "source": "mail",
       "ref": "msg-90",
       "link": "https://outlook.example/mail/90"
      }
     ],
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
   "createdAt": "2026-12-02T08:00:00+01:00",
   "updatedAt": "2026-12-02T10:31:00+01:00",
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
   "createdAt": "2026-12-02T08:00:00+01:00",
   "updatedAt": "2026-12-02T08:00:00+01:00",
   "sources": [],
   "text": "before the demo on Thursday"
  },
  {
   "id": "3",
   "kind": "note",
   "title": "Band idea: count down to the next meeting",
   "origin": "user",
   "status": "open",
   "createdAt": "2026-12-02T08:00:00+01:00",
   "updatedAt": "2026-12-02T08:00:00+01:00",
   "sources": []
  }
 ],
 "links": [
  {
   "id": "6",
   "kind": "link",
   "title": "Orion readiness checklist",
   "origin": "user",
   "status": "open",
   "createdAt": "2026-12-02T08:00:00+01:00",
   "updatedAt": "2026-12-02T08:00:00+01:00",
   "sources": [],
   "url": "https://linear.example/doc/orion"
  },
  {
   "id": "5",
   "kind": "link",
   "title": "Vendor API docs",
   "origin": "user",
   "status": "open",
   "createdAt": "2026-12-02T08:00:00+01:00",
   "updatedAt": "2026-12-02T08:00:00+01:00",
   "sources": [],
   "url": "https://vendor.example/api"
  }
 ],
 "watch": [],
 "sources": {
  "slack": {
   "ok": true,
   "checkedAt": "2026-12-02T10:30:00+01:00",
   "readUpTo": "2026-12-02T10:30:00+01:00",
   "failures": 0
  },
  "calendar": {
   "ok": true,
   "checkedAt": "2026-12-02T10:30:00+01:00",
   "readUpTo": "2026-12-02T10:30:00+01:00",
   "failures": 0
  },
  "mail": {
   "ok": true,
   "checkedAt": "2026-12-02T10:30:00+01:00",
   "readUpTo": "2026-12-02T10:30:00+01:00",
   "failures": 0
  },
  "linear": {
   "ok": false,
   "checkedAt": "2026-12-02T10:30:00+01:00",
   "error": "rate limited by Linear; trying again next sweep",
   "failures": 1
  },
  "session": {
   "ok": true,
   "checkedAt": "2026-12-02T10:30:00+01:00",
   "readUpTo": "2026-12-02T10:30:00+01:00",
   "failures": 0
  },
  "goal": {
   "ok": true,
   "checkedAt": "2026-12-02T10:30:00+01:00",
   "readUpTo": "2026-12-02T10:30:00+01:00",
   "failures": 0
  }
 },
 "failing": [
  "linear"
 ],
 "log": [
  {
   "at": "2026-12-02T10:31:00+01:00",
   "id": "2",
   "title": "Book travel for the customer demo",
   "what": "snoozed until 2026-12-03T08:00:00+01:00"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "21",
   "title": "Send the December invoice summary",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "20",
   "title": "The support desk moved to the new SSO",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "19",
   "title": "The vendor deprecates order replace in API v3 next quarter",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "18",
   "title": "Deploy freeze on test from Friday 16:00",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "17",
   "title": "Northwind: answers to the consolidated follow-up",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "16",
   "title": "Goal orion-ready: PDF or JSON for the web export?",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "15",
   "title": "Orion readiness waits for you (input needed)",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "14",
   "title": "Answer Nina on when the import can be tested",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "13",
   "title": "OPS-142: live test orders for Contoso",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "12",
   "title": "Reply to Kari about the vendor allowlist",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "11",
   "title": "Orion sync",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "10",
   "title": "Design review: report builder",
   "what": "added"
  },
  {
   "at": "2026-12-02T10:30:00+01:00",
   "id": "9",
   "title": "Standup",
   "what": "added"
  },
  {
   "at": "2026-12-02T08:00:00+01:00",
   "id": "8",
   "title": "1:1 with Ola",
   "what": "added"
  },
  {
   "at": "2026-12-02T08:00:00+01:00",
   "id": "7",
   "title": "Ola: review of the allowlist PR",
   "what": "added"
  },
  {
   "at": "2026-12-02T08:00:00+01:00",
   "id": "6",
   "title": "Orion readiness checklist",
   "what": "added"
  },
  {
   "at": "2026-12-02T08:00:00+01:00",
   "id": "5",
   "title": "Vendor API docs",
   "what": "added"
  },
  {
   "at": "2026-12-02T08:00:00+01:00",
   "id": "4",
   "title": "Ask Erik how the test environment seeds its data",
   "what": "added"
  },
  {
   "at": "2026-12-02T08:00:00+01:00",
   "id": "3",
   "title": "Band idea: count down to the next meeting",
   "what": "added"
  }
 ]
}
