# LLM Routing Strategy

## deer-flow container: harness runtime, NOT an LLM endpoint

The `deer-flow` container in `infra/docker-compose.yml` (lines 167-172) is a
**placeholder for the AGENTS_05 in-process deer-flow shim**, not an
OpenAI-compatible LLM endpoint:

```yaml
deer-flow:
  image: python:3.12-slim
  container_name: fany-deer-flow
  command: ["sleep", "infinity"]
```

This container exists to:
- Provide a standing Python runtime for future harness workloads
- Serve as the target hostname for self-hosted proxy deployments (Option B)

It does **NOT** serve LLM requests. Do not point `LLM_*_OPENAI_BASE_URL` at
`http://deer-flow:8000/v1` unless you have deployed a proxy (litellm/vLLM) in
this container.

---

## Three-category LLM routing

Every LLM call routes through
`packages/fany-llm/src/fany_llm/router.py:chat_complete(category, ...)`.
The category is a closed vocabulary defined in `fany_config.LLM_CATEGORIES`:

| Category | Default provider | Default model | Use case |
| :-- | :-- | :-- | :-- |
| `fast_extract` | Deepseek | `deepseek-chat` | Cheap, fast structured extraction. |
| `judgment` | Deepseek | `deepseek-chat` | Complex judgment tasks. |
| `critical_flag` | GLM (Zhipu) | `glm-4-plus` | Highest-stakes red-flag detection. |
| `embeddings` | Cohere (optional) | `embed-v3` | Cross-lingual embeddings (off by default). |

The router reads three environment variables per category:

```
LLM_<CATEGORY>_OPENAI_BASE_URL
LLM_<CATEGORY>_OPENAI_MODEL
LLM_<CATEGORY>_OPENAI_API_KEY
```

Example: the `fast_extract` category uses:

```
LLM_FAST_EXTRACT_OPENAI_BASE_URL=https://api.deepseek.com/v1
LLM_FAST_EXTRACT_OPENAI_MODEL=deepseek-chat
LLM_FAST_EXTRACT_OPENAI_API_KEY=<your-key>
```

A misrouted call (unknown category) fails loudly with `ValueError`.

---

## Self-hosted OpenAI-compatible proxy (litellm/vLLM)

To run a self-hosted proxy in the `deer-flow` container instead of calling
providers directly:

### 1. Deploy the proxy

Create a custom Dockerfile or override the compose entrypoint. Example with
litellm:

```yaml
deer-flow:
  image: ghcr.io/berriai/litellm:latest
  environment:
    LITELLM_MASTER_KEY: <your-master-key>
  volumes:
    - ./litellm_config.yaml:/app/config.yaml
  command: ["--config", "/app/config.yaml", "--port", "8000"]
```

Example `litellm_config.yaml`:

```yaml
model_list:
  - model_name: deepseek-chat
    litellm_params:
      model: deepseek/deepseek-chat
      api_key: <your-deepseek-key>
  - model_name: glm-4-plus
    litellm_params:
      model: zhipu/glm-4-plus
      api_key: <your-zhipu-key>

general_settings:
  master_key: <your-master-key>
```

### 2. Configure fany services

Set the environment variables to point at the proxy:

```
LLM_FAST_EXTRACT_OPENAI_BASE_URL=http://deer-flow:8000/v1
LLM_FAST_EXTRACT_OPENAI_MODEL=deepseek-chat
LLM_FAST_EXTRACT_OPENAI_API_KEY=<your-master-key>

LLM_JUDGMENT_OPENAI_BASE_URL=http://deer-flow:8000/v1
LLM_JUDGMENT_OPENAI_MODEL=deepseek-chat
LLM_JUDGMENT_OPENAI_API_KEY=<your-master-key>

LLM_CRITICAL_FLAG_OPENAI_BASE_URL=http://deer-flow:8000/v1
LLM_CRITICAL_FLAG_OPENAI_MODEL=glm-4-plus
LLM_CRITICAL_FLAG_OPENAI_API_KEY=<your-master-key>
```

Benefits of self-hosted proxy:
- All LLM traffic stays on `fany.internal` network (no public egress)
- Centralized logging, rate limiting, cost tracking
- Model fallback/routing policies

---

## Circuit-breaker behavior

The router implements a per-category circuit breaker to fail fast during
sustained provider outages (FULL_REVIEW_2 N1):

### States

1. **CLOSED** — Normal operation; requests flow through.
2. **OPEN** — Fail-fast mode; consecutive failures exceeded threshold.
3. **HALF-OPEN** — After reset timeout, allowing one probe request.

### Configuration

| Environment variable | Default | Description |
| :-- | :-- | :-- |
| `LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD` | `5` | Consecutive failures to trip breaker. |
| `LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS` | `60` | Seconds before attempting probe. |

### Behavior

1. After `N` consecutive failures, the breaker opens.
2. All calls to that category fail immediately with `CircuitBreakerOpenError`.
3. After `T` seconds, the breaker enters half-open state.
4. One probe request is allowed:
   - Success → breaker closes, normal operation resumes.
   - Failure → breaker reopens for another `T` seconds.

This prevents log spam and wasted latency during provider outages.

---

## Environment variables

### Per-category LLM configuration

| Variable | Required | Description |
| :-- | :-- | :-- |
| `LLM_FAST_EXTRACT_OPENAI_BASE_URL` | Yes | OpenAI-compatible URL for fast_extract. |
| `LLM_FAST_EXTRACT_OPENAI_MODEL` | Yes | Model name for fast_extract. |
| `LLM_FAST_EXTRACT_OPENAI_API_KEY` | Yes | API key for fast_extract. |
| `LLM_JUDGMENT_OPENAI_BASE_URL` | Yes | OpenAI-compatible URL for judgment. |
| `LLM_JUDGMENT_OPENAI_MODEL` | Yes | Model name for judgment. |
| `LLM_JUDGMENT_OPENAI_API_KEY` | Yes | API key for judgment. |
| `LLM_CRITICAL_FLAG_OPENAI_BASE_URL` | Yes | OpenAI-compatible URL for critical_flag. |
| `LLM_CRITICAL_FLAG_OPENAI_MODEL` | Yes | Model name for critical_flag. |
| `LLM_CRITICAL_FLAG_OPENAI_API_KEY` | Yes | API key for critical_flag. |
| `LLM_EMBEDDINGS_OPENAI_BASE_URL` | No | OpenAI-compatible URL for embeddings. |
| `LLM_EMBEDDINGS_OPENAI_MODEL` | No | Model name (default: `embed-v3`). |
| `LLM_EMBEDDINGS_OPENAI_API_KEY` | No | API key for embeddings. |

### Retry configuration

| Variable | Default | Description |
| :-- | :-- | :-- |
| `LLM_RETRY_MAX_ATTEMPTS` | `3` | Max retry attempts for transient failures. |
| `LLM_RETRY_BASE_BACKOFF` | `0.5` | Base backoff in seconds (exponential). |
| `LLM_RETRY_MAX_BACKOFF` | `8.0` | Maximum backoff cap in seconds. |

### Circuit-breaker configuration

| Variable | Default | Description |
| :-- | :-- | :-- |
| `LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD` | `5` | Consecutive failures to trip breaker. |
| `LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS` | `60` | Seconds before probe attempt. |

### Cost tracking

| Variable | Default | Description |
| :-- | :-- | :-- |
| `LLM_COST_TRACKING_ENABLED` | `true` | Enable/disable cost tracking. |
| `LLM_RATE_CARD_FAST_EXTRACT_INPUT` | `0.00015` | USD per 1k input tokens. |
| `LLM_RATE_CARD_FAST_EXTRACT_OUTPUT` | `0.0006` | USD per 1k output tokens. |
| `LLM_RATE_CARD_JUDGMENT_INPUT` | `0.0015` | USD per 1k input tokens. |
| `LLM_RATE_CARD_JUDGMENT_OUTPUT` | `0.006` | USD per 1k output tokens. |
| `LLM_RATE_CARD_CRITICAL_FLAG_INPUT` | `0.005` | USD per 1k input tokens. |
| `LLM_RATE_CARD_CRITICAL_FLAG_OUTPUT` | `0.015` | USD per 1k output tokens. |

---

## Capability slots (embedding / reranking / decision / doc-parse)

Beyond chat categories, four capability slots follow the same
`base_url + model + api_key` triple principle
(`packages/fany-config/src/fany_config/provider_slots.py`):

| Slot | Canonical env | Route built from base_url |
| :-- | :-- | :-- |
| embedding | `FANY_EMBEDDING_BASE_URL/_MODEL/_API_KEY` | Azure root -> `{origin}/openai/v1` (feeds the `embeddings` category, wins over `LLM_EMBEDDINGS_OPENAI_*`) |
| reranking | `FANY_RERANKING_*` | Azure -> `{origin}/providers/cohere/v2/rerank`; else `{base}/v2/rerank` (Cohere v2 wire, TF-IDF fallback in the graph linker) |
| decision | `FANY_DECISION_*` | Azure -> `{origin}/providers/microsoft/v1/systemone`; else `{base}/systemone` (`fany_llm.decision.decide`; **no product call site yet**) |
| doc-parse | `FANY_DOC_PARSE_*` | Azure -> `{origin}/providers/cohere/v2/parse`; else `{base}/v2/parse` (Docling-failure fallback in ingestion, `via=cohere_parse_fallback`, replaces Mistral OCR) |

`base_url` is the provider root (Azure AI Foundry example:
`https://hotepconseil.services.ai.azure.com` for all four, models
`text-embedding-3-large`, `Cohere-rerank-v5-fast`, `Decision-1.1`,
`Cohere-parse-v5.1`). Known route suffixes on the base
(`/openai/v1`, `/providers/cohere/v2/rerank`, ...) are stripped
before the capability route is appended. Auth is Bearer always,
plus the `api-key` header on Azure hosts. Deprecated
`AZURE_OPENAI_*_ENDPOINT/_MODEL/_API_KEY` aliases
(`AZURE_OPENAI_DOCUMENTINTELLIGENCE_*` for doc-parse) still work;
canonical `FANY_*` wins. Partial triples fail boot naming the
missing vars.

Honest limit: these wire shapes are **unverified live** — probe keys
were masked/truncated and Azure returned 401 during development, so
clients parse defensively. Verify with real keys before relying on
them.

## References

- `packages/fany-llm/src/fany_llm/router.py` — Routing logic and circuit breaker.
- `infra/docker-compose.yml` (lines 167-172) — deer-flow container definition.
- `packages/fany-config/src/fany_config/settings.py` — Environment variable schema.
- `FULL_REVIEW_2.md` (section D2+J1) — Routing strategy audit.
- `FULL_REVIEW_2.md` (section N1) — Circuit-breaker implementation.
