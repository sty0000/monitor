# Monitor Collection and Alert Evaluation

## Collection

The current `GPUCollector` uses configured telemetry sources and degrades locally when optional sources fail.

Supported production sources include:

- `nvidia-smi` for baseline GPU fields;
- optional NVML;
- optional DCGM health and advanced telemetry;
- process inspection and system memory when available.

A missing optional source is represented as collector errors or unavailable fields, not fabricated zero values.

## Evaluation

`state_machine.py` evaluates warmup, arming, active workload, low usage, no process, high temperature, GPU error, cooldown and recovery behavior.

The evaluator is being prepared for M5 extraction. It must not own network notification, JSONL persistence or Flask behavior.

## Training status roadmap

M4 will add `TrainingStatus`, `TrainingProbe`, `ProcessTrainingProbe` and `FilesystemTrainingProbe`. Until then, GPU process presence is only a generic process signal, not a framework-specific training completion guarantee.

## Testing

Collector and state-machine tests use fixtures and fakes; they do not require a live NVIDIA device. Real NVIDIA/DCGM validation remains a blocked target-environment task in the implementation plan.
