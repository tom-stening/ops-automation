# Phone alerts for failed workflows

GitHub emails a scheduled workflow's failure only to whoever last edited its
cron line, and that email lands in the triage pipeline. The shared
[`notify-failure.yml`](../.github/workflows/notify-failure.yml) sends a push
notification through [ntfy](https://ntfy.sh) instead.

**It is off by default.** Nothing is sent until a repo turns it on, because the
alert goes to an outside service (ntfy.sh, or your own ntfy server).

## What an alert contains

| `detail` | Title | Message | Tap opens |
| --- | --- | --- | --- |
| `minimal` | Workflow failed | "A workflow run failed. Check GitHub Actions." | nothing |
| `link` | Failed: owner/repo | "Ops failed in owner/repo." | the run on GitHub |
| `auto` (default) | `link` for a repo known to be public, `minimal` otherwise | | |

A repo known to be private or internal always gets the minimal alert, even with
`detail: link`. Scheduled runs carry no repository details in their event, so
under `auto` they send the minimal alert; pass `detail: link` only in a public
repo if you want the link there. No alert ever includes logs, commit messages, branch names or author
details.

## Turning it on

1. Install the ntfy app (Android or iOS) and subscribe to a new topic with a
   long random name, for example the output of
   `python -c "import secrets; print('ops-' + secrets.token_urlsafe(18))"`.
   On ntfy.sh anyone who knows the topic can read it, so treat the name like a
   password and don't reuse it.
2. In each repo that should alert: *Settings → Secrets and variables → Actions*:
   - Secret `NTFY_TOPIC` = the topic name.
   - Variable `OPS_NOTIFY_ENABLED` = `true`.
3. Add the job from [`examples/notify-failure.yml`](../examples/notify-failure.yml)
   to the workflow, listing the jobs to watch under `needs`.
4. Test it from a terminal (sends one alert):
   `NTFY_TOPIC=<topic> python scripts/notify_failure.py --enabled true --detail minimal`

To turn alerts off, set `OPS_NOTIFY_ENABLED` to `false` or delete it. A
self-hosted server goes in the `server` input; one that needs sign-in takes an
access token as the `ntfy-token` secret.
