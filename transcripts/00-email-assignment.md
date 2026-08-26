# Email assignment (raw intake)

Checked personal Gmail via `gws gmail users getProfile` on 2026-08-26.
Authenticated account: `max.petrusenko@gmail.com` (this host's `gws` is the personal mailbox).
`gog` refresh token missing; not used.

## Query

```
characterquilt OR "character quilt" OR "campaign audit" OR "technical screen" newer_than:14d
```

Also: `from:bhairav OR from:characterquilt OR filename:zip (in:spam OR in:inbox OR in:anywhere) newer_than:14d`

## Hits

### 1. Direct assignment (this is the task)

- id: `1a03bb1bcbbef583`
- From: bhairav@characterquilt.com
- Date: Tue, 25 Aug 2026 18:31:38 -0700
- Subject: CharacterQuilt technical screen
- Attachment: `01-campaign-audit-v4.zip` (22225 bytes)
- Body (plain text):

```
Hey max,

Here's the first technical screen, attached.

Everything you need is in TASK.md inside the zip. Target is about two
hours; please stop at two and a half. There's no timer running from
when you open this, so start when you have a clear block.

We expect you to work with a coding agent — Claude Code, Codex,
whatever you normally use — and to send back the repo with its git
history plus the raw transcript of the session, dead ends included. We
read the transcript closely; how you work with the agent matters more
to us than the final diff.

Two things worth knowing going in:

- A green run doesn't mean much here. The make targets already pass on
the starter. Read the actual output before you trust it.
- `make audit` is worth running early. It doesn't pass or fail
anything, it just prints what the code actually does. It's the fastest
way to see what you're dealing with.
- Whatever you decide not to fix, write it down. "I saw this, here's
why I left it" reads better than silence — nobody is expected to get
everything.

Shout if anything's unclear.

Cheers,
Bhairav
```

### 2. YC Work at a Startup thread

- 2026-08-25 19:22 UTC: Bhairav via WAS. Background looks like a strong fit. First step is async takehome, ~2 hours, coding agents allowed. Process: two async takehomes, paid work trial, references, offer.
- 2026-08-26 07:06 +0800: Max replied "I would love to learn more."
- 2026-08-26 01:31 UTC: Bhairav: zip sent to max.petrusenko@gmail.com; check inbox and spam.

Company: CharacterQuilt, YC, computer-use agents for enterprise marketing campaigns. https://characterquilt.com

## Path note

`/Users/maxpetrusenko/Documents/Codex/2026-08-26/what/work/characterquilt/01-campaign-audit-v4` is the Codex unzip of that zip (`git init`, no commits). Not a bug. Cursor workspace is `/Users/maxpetrusenko/Desktop/01-campaign-audit-v4` (starter files match; Desktop had no git until this session).
