# Monitor Notifications and Control Commands

## Notification boundaries

`NotificationPolicy` determines message templates, recovery and escalation. `NotificationService` routes through configured channel adapters and supports failover.

Channels may fail independently. Failures are observable through events and health but must not corrupt Runtime state.

## Control commands

Current M2 command names include:

```text
notify.enable
notify.disable
notify.low_usage.enable
notify.low_usage.disable
notify.test
gpu_error.mute
alert.acknowledge
alert.silence
config.reload
```

Hub uses a separate restricted text command adapter. It only supports configured nodes and whitelisted actions. It must not execute arbitrary shell, URLs, systemd commands or config changes.

## Authorization and audit

Dashboard write APIs require dashboard authentication. Hub APIs require Hub authentication. WeCom Bridge verifies platform input and then sender authorization. A successful signature check does not replace user authorization.

Control events retain only request ID, source, actor, command name, result code and status. Sensitive values are redacted recursively.

## Future work

M2-T6 is blocked pending a controlled multi-Agent integration environment for true Dashboard/CLI/Hub/Bridge same-target equivalence testing.
