# Feasibility report template

> Copy this and replace `<>` with the audit results. The report is written for a person, not for a machine.

---

# Local music generation feasibility report

**Verdict: <GO / GO (staged) / NO-GO>**

## Machine

| Item | Value |
|---|---|
| System | <Windows 11 / macOS 15 / Ubuntu 24.04> |
| GPU | <RTX 4060 · 8 GB> |
| RAM | <32 GB> |
| Free space on the target drive | <98 GB> |
| Existing install | <none / songforge 0.2.0> |

## Can it run

<One sentence. Example: it runs, but 8 GB of VRAM means staged mode, and a 2-minute song takes about 4 minutes.>

## Which configuration

| Setting | Value | Why |
|---|---|---|
| Backend | <vLLM + PyTorch> | <NVIDIA card> |
| Language model precision | <fp8> | <the recommendation for the 8 GB tier> |
| staged | <on> | <not enough VRAM; the models load in turn> |
| Audio VRAM budget | <6.5 GB> | <the default 3.5 GB OOMs> |

## Roughly how slow

| Stage | Estimate |
|---|---|
| Download the models | <about 15 minutes (ModelScope 16 MB/s)> |
| First start, including compilation | <2–4 minutes> |
| 30 seconds of instrumental | <1–2 minutes> |
| 2 minutes with vocals | <4–6 minutes> |

## Where it gets stuck

<List the real bottleneck. Example: the official PyTorch CDN serves only 0.4 MB/s, so the SJTU mirror is needed; otherwise the torch package alone takes an hour.>

## Risks

- <The first compilation can hit the Windows path length limit; put the cache root on a short path>
- <With 8 GB of VRAM, running the LM and the audio models together OOMs; staged is mandatory>
- <The model weights are under the ACE Music Community License, not a plain open-source licence>

## Next step

<Once confirmed I will: install to X, download the models from Y, run a 10-second test song, and then start making music.>

---
