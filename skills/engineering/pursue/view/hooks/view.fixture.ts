// A goal.py view document from a demo goal, for the tests.

import type { ViewDoc } from '../types'

export const DOC: ViewDoc = {
  "version": 1,
  "now": "2026-11-28T11:12+01:00",
  "workspace": "/ws",
  "session": "session-1",
  "goal": {
    "slug": "stakeholder-feedback",
    "statement": "Implement all of the stakeholder feedback from the grilling and get it deployed to test",
    "environment": "test",
    "goalIssue": "MSITE-301",
    "phase": "active",
    "day": 1,
    "updatedAt": "2026-11-28T11:07+01:00",
    "tickets": {
      "total": 10,
      "deliver": 5,
      "quick": 5,
      "delivered": 0,
      "promoted": 0,
      "inBatches": 9,
      "queued": 1,
      "dropped": 0,
      "parked": 2
    },
    "checks": [
      {
        "text": "Memorial page loads in under 2 s on test",
        "status": "open"
      },
      {
        "text": "Stakeholder walkthrough passes on test",
        "status": "open"
      }
    ],
    "batches": [
      {
        "slug": "sf-b1",
        "lane": "deliver",
        "phase": "final-review",
        "tickets": [
          "MSITE-302",
          "MSITE-303",
          "MSITE-304"
        ],
        "prs": null,
        "parkedOn": null,
        "stackedOn": null,
        "readyAt": null,
        "mergedAt": null,
        "reverted": null,
        "isOpen": true
      },
      {
        "slug": "sf-b2",
        "lane": "deliver",
        "phase": "parked on Q1",
        "tickets": [
          "MSITE-310",
          "MSITE-311"
        ],
        "prs": null,
        "parkedOn": "Q1",
        "stackedOn": null,
        "readyAt": null,
        "mergedAt": null,
        "reverted": null,
        "isOpen": true
      },
      {
        "slug": "sf-q1",
        "lane": "quick",
        "phase": "ready",
        "tickets": [
          "MSITE-305",
          "MSITE-306",
          "MSITE-307",
          "MSITE-308"
        ],
        "prs": 6012,
        "parkedOn": null,
        "stackedOn": null,
        "readyAt": "2026-11-28T11:07+01:00",
        "mergedAt": null,
        "reverted": null,
        "isOpen": true
      }
    ],
    "inFlight": [
      "sf-b1"
    ],
    "round": {
      "due": true,
      "text": "due: sf-q1",
      "last": null
    },
    "usage": {
      "reading": 41.0,
      "cap": 60.0,
      "read": "5 min ago"
    },
    "wait": null,
    "authority": {
      "on": true,
      "words": "I give you permission to approve and merge on my behalf"
    },
    "heartbeat": {
      "kind": "recurring",
      "lastBeat": "5 min ago"
    },
    "hook": {
      "lastSeen": "5 min ago",
      "seen": true
    },
    "questions": [
      {
        "id": "Q1",
        "title": "Rejected guestbook entries: hide or delete?",
        "kind": "decision",
        "blocks": [
          "batch:sf-b2"
        ],
        "weight": 2,
        "askedAt": "2026-11-28T11:07+01:00",
        "asked": "5 min ago",
        "context": "MSITE-310 adds the guestbook moderation queue. The final review on sf-b2's first ticket found that a moderator who rejects an entry today **deletes** it; the stakeholder notes say \"hide, don't delete\", but the grilling never settled whether a rejected entry can be restored, or for how long. Restoring needs a `rejectedAt` column and a migration, which moves MSITE-310 from about 120 to about 260 production lines.\n\nEvidence: review finding F3 on `GuestbookModerationService.cs:88`; stakeholder notes 2026-11-20, item 7.",
        "options": [
          {
            "label": "Hide, restorable for 30 days",
            "text": "add `rejectedAt`, a nightly purge after 30 days, and a Restore action in the moderation queue. One migration; MSITE-310 grows to about 260 lines and stays in the deliver lane.",
            "recommended": true
          },
          {
            "label": "Hide, never purge",
            "text": "add `rejectedAt` and a Restore action, keep rejected entries forever. Same migration, no purge job; the table grows.",
            "recommended": false
          },
          {
            "label": "Delete, as today",
            "text": "keep the current behaviour and file the stakeholder's note as a follow-up. No migration.",
            "recommended": false
          }
        ],
        "recommendation": "Hide, restorable for 30 days: it matches \"hide, don't delete\" and bounds the table; the purge is one small job.",
        "applying": "I put the ruling in the fixer's brief for sf-b2 and in brief.md (dated, Q1). For \"Delete, as today\" I file a follow-up for the stakeholder note instead."
      },
      {
        "id": "Q2",
        "title": "Promote main to test while someone tests there?",
        "kind": "decision",
        "blocks": [
          "promotion"
        ],
        "weight": 1,
        "askedAt": "2026-11-28T11:07+01:00",
        "asked": "5 min ago",
        "context": "Promotion to test is ready: `main` at `a41c9e2` holds sf-q1 and everything merged before it. Someone else is testing on test right now (pipeline 116 shows a manual run by another developer 40 minutes ago), and promoting replaces what they are testing.",
        "options": [
          {
            "label": "Promote now",
            "text": "open the main → test pull request and complete it; their session on test gets our build.",
            "recommended": false
          },
          {
            "label": "Promote tonight",
            "text": "I prepare the pull request and complete it after 18:00, when test is usually idle.",
            "recommended": true
          },
          {
            "label": "Wait for your word",
            "text": "I keep the pull request ready and ask again at your next check-in.",
            "recommended": false
          }
        ],
        "recommendation": "Promote tonight: test is idle then and nothing else waits on it.",
        "applying": "I record your answer and act on it; promotion never happens without it."
      }
    ],
    "answered": 0,
    "events": [
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "Q2 raised: Promote main to test while someone tests there?",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "Q1 raised: Rejected guestbook entries: hide or delete?",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "sf-q1 ready for the next merge round",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-311 building",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-310 building",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-308 merged",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-307 merged",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-306 merged",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-305 merged",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-304 building",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-303 building",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      },
      {
        "at": "2026-11-28T11:07+01:00",
        "text": "MSITE-302 building",
        "ago": "5 min ago",
        "time": "Sat 11:07"
      }
    ]
  },
  "others": []
}
