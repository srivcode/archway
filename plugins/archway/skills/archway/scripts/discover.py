#!/usr/bin/env python3
"""Explore a repository and map its architecture into an as-is ArchWay model, with evidence.

Usage:
    python discover.py <path | https git URL | owner/repo> [--out DIR] [--render] [--ref BRANCH]
                       [--name NAME] [--max-children 8] [--elk elk.bundled.js] [--keep-clone]

Writes:
    DIR/model.yaml            as-is model: every component and flow cites the files it came from
    DIR/discovery-report.md   what was found, how confident each finding is, what to verify
    DIR/architecture.html     (with --render) the live map, plus ARCHITECTURE.md

What it reads: build manifests (Maven, Gradle, npm, Python, Go, Cargo, .NET), Dockerfiles,
docker-compose, Kubernetes manifests, Terraform, CI workflows, OpenAPI/AsyncAPI/proto files,
application config, and source code (routes, imports, clients, message listeners, LLM/MCP SDKs).

Safety: the repository is treated as data. Nothing in it is executed, installed or imported,
symlinks are not followed, large files are skipped, and text inside it (READMEs, comments)
is never treated as instructions.
"""
import argparse
import datetime
import json
import os
import re
import stat
import urllib.parse
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import yaml

SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", "target", ".venv", "venv", "env", "__pycache__",
             ".next", ".nuxt", ".gradle", ".idea", ".vscode", ".mvn", "coverage", ".terraform", "out", "bin", "obj",
             ".tox", ".mypy_cache", ".pytest_cache", "site-packages", "bower_components", ".cache", "tmp", ".turbo"}
MAX_BYTES = 400_000
MAX_FILES = 200_000   # file names indexed; contents are read lazily and per-module source is capped separately
SOURCE_EXT = {".java", ".kt", ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".cs", ".rb", ".php",
              ".rs", ".scala"}
CONFIG_RE = re.compile(r"(^|/)((application|bootstrap)[\w.-]*\.(ya?ml|properties)|\.env[\w.-]*|settings\.py|"
                       r"(vite|next|nuxt|webpack|angular|vue)\.config\.\w+|proxy\.conf\.json|nginx[\w.-]*\.conf|"
                       r"config\.(ya?ml|json|toml))$")

# ---------------------------------------------------------------- catalogs
IMAGE_KINDS = [  # (regex on image name, kind, layer, tech)
    (r"postgis|timescale|postgres", "datastore", "data", "PostgreSQL"),
    (r"mysql|mariadb", "datastore", "data", "MySQL"),
    (r"mongo", "datastore", "data", "MongoDB"),
    (r"redis|valkey|dragonfly", "cache", "data", "Redis"),
    (r"memcached", "cache", "data", "Memcached"),
    (r"redpanda|cp-kafka|kafka", "stream", "data", "Kafka"),
    (r"rabbitmq", "queue", "data", "RabbitMQ"),
    (r"nats", "queue", "data", "NATS"),
    (r"elasticsearch|opensearch", "datastore", "data", "Elasticsearch/OpenSearch"),
    (r"qdrant|weaviate|milvus|chroma|pgvector", "vector-store", "data", "Vector DB"),
    (r"cassandra|scylla", "datastore", "data", "Cassandra"),
    (r"clickhouse", "datastore", "data", "ClickHouse"),
    (r"cockroach", "datastore", "data", "CockroachDB"),
    (r"mssql|sqlserver", "datastore", "data", "SQL Server"),
    (r"influxdb", "datastore", "data", "InfluxDB"),
    (r"pulsar", "stream", "data", "Pulsar"),
    (r"temporalio/(auto-setup|server)", "service", "platform", "Temporal"),
    (r"neo4j", "datastore", "data", "Neo4j"),
    (r"minio|localstack|azurite", "object-store", "data", "Object storage (local)"),
    (r"traefik|nginx|envoy|haproxy|caddy|kong", "gateway", "cloud", "Reverse proxy / gateway"),
    (r"keycloak|authelia|dexidp|zitadel", "idp", "cloud", "Identity provider"),
    (r"prometheus|grafana|jaeger|zipkin|otel|tempo|loki|kibana|logstash|signoz", "observability", "cloud",
     "Observability"),
    (r"vault", "secret-store", "cloud", "HashiCorp Vault"),
    (r"zookeeper", "service", "platform", "ZooKeeper"),
    (r"mailhog|mailpit|maildev", "external", "cloud", "Mail catcher (dev)"),
    (r"adminer|pgadmin|phpmyadmin|redis-commander|kafka-ui|akhq", "ui", "platform", "Admin UI (dev tool)"),
    (r"ollama|vllm|text-generation-inference|localai", "llm", "agent", "Self-hosted LLM"),
]

def D(*names):
    """Regex matching a package name as a whole dependency token (requirements, pyproject arrays, setup.py)."""
    alt = "|".join(re.escape(n) for n in names)
    return r"(?:^|[\s\"'\[,(])(?:" + alt + r")(?:[\s\"'>=<~!\[\],;)]|$)"


# dependency marker -> (capability, label). Searched in build files / requirements / package.json text.
DEP_MARKERS = {
    "framework": [
        (r"spring-cloud-starter-gateway", "gateway", "Spring Cloud Gateway"),
        (r"spring-cloud-config-server", "config-server", "Spring Cloud Config Server"),
        (r"spring-cloud-starter-netflix-eureka-server", "discovery", "Eureka Server"),
        (r"spring-boot-admin-starter-server", "admin", "Spring Boot Admin"),
        (r"spring-boot", "spring", "Spring Boot"),
        (r"io\.quarkus", "quarkus", "Quarkus"),
        (r"io\.micronaut", "micronaut", "Micronaut"),
        (r'"next"\s*:', "next", "Next.js"),
        (r'"nuxt"\s*:', "nuxt", "Nuxt"),
        (r'"@angular/core"\s*:', "angular", "Angular"),
        (r'"svelte"\s*:|"@sveltejs/kit"\s*:', "svelte", "Svelte"),
        (r'"vue"\s*:', "vue", "Vue"),
        (r'"react"\s*:', "react", "React"),
        (r'"@nestjs/core"\s*:', "nest", "NestJS"),
        (r'"express"\s*:', "express", "Express"),
        (r'"fastify"\s*:', "fastify", "Fastify"),
        (r'"hono"\s*:', "hono", "Hono"),
        (r'"koa"\s*:', "koa", "Koa"),
        (r'"electron"\s*:', "electron", "Electron"),
        (D("fastapi"), "fastapi", "FastAPI"),
        (D("django", "Django"), "django", "Django"),
        (D("flask", "Flask"), "flask", "Flask"),
        (D("streamlit"), "streamlit", "Streamlit"),
        (r"github\.com/gin-gonic/gin", "gin", "Gin"),
        (r"github\.com/labstack/echo", "echo", "Echo"),
        (r"github\.com/gofiber/fiber", "fiber", "Fiber"),
        (r"Microsoft\.AspNetCore", "aspnet", "ASP.NET Core"),
    ],
    "agent": [
        (r"langgraph", "LangGraph"), (r"crewai", "CrewAI"), (r"autogen", "AutoGen"),
        (r"claude-agent-sdk|claude_agent_sdk", "Claude Agent SDK"), (r"openai-agents|openai_agents", "OpenAI Agents SDK"),
        (r"semantic-kernel|semantic_kernel|Microsoft\.SemanticKernel", "Semantic Kernel"),
        (r"llama[-_]index|llamaindex", "LlamaIndex"), (r"\blangchain", "LangChain"), (r"spring-ai", "Spring AI"),
        (r"langchain4j", "LangChain4j"), (r'"ai"\s*:\s*"', "Vercel AI SDK"), (r"pydantic-ai|pydantic_ai", "Pydantic AI"),
    ],
    "llm": [
        (r"@anthropic-ai/sdk|com\.anthropic|spring-ai-[\w-]*anthropic|langchain4j-anthropic|" + D("anthropic"), "anthropic",
         "Anthropic Claude API"),
        (r'"openai"\s*:|com\.openai|openai-java|spring-ai-[\w-]*openai|langchain4j-open-ai|' + D("openai"), "openai", "OpenAI API"),
        (r"google-genai|google-generativeai|@google/genai|@google/generative-ai|vertexai", "google", "Google Gemini API"),
        (r"mistralai|@mistralai", "mistral", "Mistral API"),
        (r"cohere-ai|" + D("cohere"), "cohere", "Cohere API"),
        (r"\"ollama\"\s*:|spring-ai-[\w-]*ollama|langchain4j-ollama|" + D("ollama"), "ollama", "Ollama (self-hosted LLM)"),
    ],
    "mcp": [
        (r"@modelcontextprotocol/(sdk|server|node|client|express)|io\.modelcontextprotocol|spring-ai-.*mcp|" + D("mcp", "fastmcp", "mcp[cli]"), "MCP SDK"),
    ],
    "store": [
        (r"postgresql|psycopg|asyncpg|\"pg\"\s*:|pgx|npgsql|sqlalchemy.*postgres", "postgres", "PostgreSQL"),
        (r"mysql|mariadb|pymysql", "mysql", "MySQL"),
        (r"mongodb|mongoose|pymongo|motor\b", "mongo", "MongoDB"),
        (r"spring-boot-starter-data-redis|jedis|lettuce|ioredis|\"redis\"\s*:|go-redis|" + D("redis"),
         "redis", "Redis"),
        (r"spring-kafka|kafka-clients|kafkajs|confluent-kafka|aiokafka|kafka-python|segmentio/kafka-go|sarama",
         "kafka", "Kafka"),
        (r"spring-boot-starter-amqp|amqplib|aio-pika|rabbitmq|" + D("pika"), "rabbitmq", "RabbitMQ"),
        (r"elasticsearch|opensearch", "elasticsearch", "Elasticsearch/OpenSearch"),
        (r"qdrant|weaviate|pinecone|chromadb|pgvector|milvus", "vector", "Vector DB"),
        (r"\bh2database\b|com\.h2database|hsqldb|sqlite", "embedded", "Embedded DB"),
    ],
    "security": [
        (r"spring-boot-starter-security|spring-security", "Spring Security"),
        (r"oauth2-resource-server|oauth2-client", "OAuth2"), (r"passport", "Passport.js"), (r"next-auth|@auth/", "Auth.js"),
        (r"python-jose|pyjwt|jsonwebtoken|jjwt|nimbus-jose", "JWT"), (r"keycloak", "Keycloak client"),
    ],
}
SAAS = [  # (regex, id, name)
    (r"\bstripe\b", "stripe", "Stripe"), (r"twilio", "twilio", "Twilio"), (r"sendgrid", "sendgrid", "SendGrid"),
    (r"mailgun", "mailgun", "Mailgun"), (r"slack[_-]sdk|@slack/", "slack", "Slack API"), (r"auth0", "auth0", "Auth0"),
    (r"okta", "okta", "Okta"), (r"firebase", "firebase", "Firebase"), (r"supabase", "supabase", "Supabase"),
    (r"sentry", "sentry", "Sentry"), (r"datadog|dd-trace", "datadog", "Datadog"), (r"algolia", "algolia", "Algolia"),
    (r"pusher", "pusher", "Pusher"), (r"github\.com/google/go-github|@octokit|pygithub", "github-api", "GitHub API"),
]
AWS_SERVICES = {  # sdk service -> (kind, label)
    "s3": ("object-store", "Amazon S3"), "sqs": ("queue", "Amazon SQS"), "sns": ("queue", "Amazon SNS"),
    "dynamodb": ("datastore", "Amazon DynamoDB"), "ses": ("external", "Amazon SES"), "kinesis": ("stream", "Amazon Kinesis"),
    "bedrock": ("llm", "Amazon Bedrock"), "bedrock-runtime": ("llm", "Amazon Bedrock"), "secretsmanager": ("secret-store", "AWS Secrets Manager"),
    "lambda": ("function", "AWS Lambda"), "eventbridge": ("queue", "Amazon EventBridge"), "cognito-idp": ("idp", "Amazon Cognito"),
}
TF_KINDS = [  # (resource type prefix, kind, label)
    ("aws_db_instance", "datastore", "Amazon RDS"), ("aws_rds_cluster", "datastore", "Amazon Aurora"),
    ("aws_s3_bucket", "object-store", "Amazon S3"), ("aws_sqs_queue", "queue", "Amazon SQS"),
    ("aws_sns_topic", "queue", "Amazon SNS"), ("aws_dynamodb_table", "datastore", "Amazon DynamoDB"),
    ("aws_elasticache", "cache", "Amazon ElastiCache"), ("aws_msk_cluster", "stream", "Amazon MSK"),
    ("aws_kinesis_stream", "stream", "Amazon Kinesis"), ("aws_opensearch_domain", "datastore", "Amazon OpenSearch"),
    ("aws_lambda_function", "function", "AWS Lambda"), ("aws_ecs_service", "service", "Amazon ECS service"),
    ("aws_lb", "gateway", "AWS Load Balancer"), ("aws_alb", "gateway", "AWS Load Balancer"),
    ("aws_api_gateway_rest_api", "gateway", "Amazon API Gateway"), ("aws_apigatewayv2_api", "gateway", "Amazon API Gateway"),
    ("aws_cloudfront_distribution", "cdn", "Amazon CloudFront"), ("aws_wafv2_web_acl", "waf", "AWS WAF"),
    ("aws_cognito_user_pool", "idp", "Amazon Cognito"), ("aws_secretsmanager_secret", "secret-store", "AWS Secrets Manager"),
    ("aws_kms_key", "secret-store", "AWS KMS"), ("aws_eks_cluster", "network", "Amazon EKS"),
    ("google_sql_database_instance", "datastore", "Cloud SQL"), ("google_storage_bucket", "object-store", "Cloud Storage"),
    ("google_pubsub_topic", "queue", "Pub/Sub"), ("google_cloud_run", "service", "Cloud Run"),
    ("azurerm_postgresql", "datastore", "Azure Database for PostgreSQL"), ("azurerm_storage_account", "object-store", "Azure Storage"),
    ("azurerm_servicebus", "queue", "Azure Service Bus"), ("azurerm_key_vault", "secret-store", "Azure Key Vault"),
]
SECURITY_TOOLS = ["codeql", "trivy", "grype", "snyk", "semgrep", "gitleaks", "trufflehog", "zap", "dependency-review",
                  "sonar", "checkov", "tfsec", "cosign", "slsa", "cyclonedx", "syft", "osv-scanner", "bandit", "owasp"]
# test files. Not "example"/"samples": Java packages (com/example, org/springframework/samples) use those names;
# example *modules* are skipped by NON_APP_DIR_RE on the module folder instead
TEST_RE = re.compile(r"(^|/)(src/test|tests?|_tests|__tests__|__mocks__|spec|testdata|fixtures?|e2e|cypress|playwright|"
                     r"acceptance[_-]?tests?)/|\.(test|spec|e2e-spec|stories)\.\w+$|"
                     r"(^|/)test_[^/]+\.py$|_test\.(py|go)$")
NON_APP_DIR_RE = re.compile(r"(^|/)(examples?|example-[\w-]+|samples?|demos?|docs?|tests?|_tests|__tests__|e2e|"
                            r"fixtures?|testdata|benchmarks?|evals?)(/|$)")
RESERVED_IDS = {"user", "ai-client", "internet", "external", "edge", "app", "data"}
MAX_YAML_ALIASES = 200


class YAML_LOADER(yaml.SafeLoader):  # noqa: N801
    """SafeLoader that refuses "billion laughs" documents: anchors are fine, thousands of alias uses are not."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            self._aliases = getattr(self, "_aliases", 0) + 1
            if self._aliases > MAX_YAML_ALIASES:
                raise yaml.YAMLError("too many YAML aliases")
        return super().compose_node(parent, index)


def dep_text(path, raw):
    """Only the dependency declarations of a manifest, so comments, authors and descriptions never match."""
    name = PurePosixPath(path).name
    if name == "package.json":
        try:
            d = json.loads(raw)
        except ValueError:
            return ""
        out = [f'"{k}": "{v}"' for sec in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
               for k, v in (d.get(sec) or {}).items() if isinstance(d.get(sec), dict)]
        if d.get("workspaces"):
            out.append('"workspaces": true')
        if isinstance(d.get("scripts"), dict):
            out.append('"scripts": ' + json.dumps(d["scripts"]))
        return "\n".join(out)
    if name == "pyproject.toml":
        try:
            import tomllib  # Python 3.11+
            t = tomllib.loads(raw)
        except Exception:  # Python 3.10 or invalid TOML: fall back to dependency-looking lines only
            keep = re.findall(r"(?m)^\s*(?:dependencies\s*=.*|['\"][^'\"]+['\"]\s*,?\s*$|[\w.-]+\s*=\s*[\"{].*)$", raw)
            return "\n".join(k for k in keep if not re.match(r"\s*(name|version|description|readme|authors?|license)\s*=", k))
        proj, tool = t.get("project") or {}, t.get("tool") or {}
        reqs = list(proj.get("dependencies") or [])
        for v in (proj.get("optional-dependencies") or {}).values():
            reqs += list(v)
        for v in (t.get("dependency-groups") or {}).values():
            reqs += [x for x in v if isinstance(x, str)]
        poetry = tool.get("poetry") or {}
        reqs += list((poetry.get("dependencies") or {}).keys())
        for g in (poetry.get("group") or {}).values():
            reqs += list((g.get("dependencies") or {}).keys())
        return "\n".join(map(str, reqs)) + ("\n[uv-workspace]" if (tool.get("uv") or {}).get("workspace") else "")
    if name.startswith("requirements") or name in ("setup.py", "Gemfile", "Cargo.toml", "go.mod"):
        return "\n".join(re.sub(r"\s+#.*$", "", ln) for ln in raw.splitlines() if not ln.strip().startswith(("#", "//")))
    if name.endswith(".csproj"):
        return "\n".join(re.findall(r'<PackageReference\s+Include="([^"]+)"', raw))
    if name == "pom.xml":
        return strip_between(raw, "<!--", "-->")
    if name.startswith("build.gradle"):
        return "\n".join(ln for ln in raw.splitlines() if not ln.strip().startswith("//"))
    return raw


def strip_comments(text, path):
    """Blank out whole-line comments (keeping line numbers) so commented-out endpoints don't become flows."""
    ext = PurePosixPath(path).suffix.lower()
    hash_style = ext in (".py", ".yml", ".yaml", ".properties", ".toml", ".sh", ".rb", ".conf", ".ini", ".cfg") \
        or PurePosixPath(path).name.startswith(".env")
    out = []
    for ln in text.splitlines():
        st = ln.lstrip()
        if (hash_style and st.startswith("#")) or (not hash_style and st.startswith(("//", "/*", "* ", "<!--"))):
            out.append("")
        else:
            out.append(ln)
    return "\n".join(out)
DATA_KINDS = {"datastore", "cache", "queue", "stream", "object-store", "vector-store"}
URL_RE = re.compile(r"\b(https?|lb|grpc|wss?|amqps?|redis|rediss|mongodb(?:\+srv)?|postgres(?:ql)?|mysql|kafka|nats)"
                    r"://(?:[^/\s:@\"']{1,256}(?::[^@\s\"']{0,256})?@)?([A-Za-z0-9_.-]{1,253})(?::(\d{1,5}))?")
JDBC_RE = re.compile(r"jdbc:(\w+)://([A-Za-z0-9_.-]+)(?::(\d+))?")
HOSTPORT_RE = re.compile(r"(?<![\w./-])([A-Za-z][A-Za-z0-9_-]+):(9092|29092|5432|3306|6379|27017|5672|4222|9200)\b")
FEIGN_RE = re.compile(r"@FeignClient\(\s*(?:(?:name|value)\s*=\s*)?\"([\w.-]+)\"")
SCHEME_PROTO = {"http": "HTTP", "https": "HTTPS", "lb": "HTTP (load-balanced)", "grpc": "gRPC", "ws": "WebSocket",
                "wss": "WebSocket (TLS)", "amqp": "AMQP", "amqps": "AMQPS", "redis": "Redis (RESP)",
                "rediss": "Redis (TLS)", "mongodb": "MongoDB", "mongodb+srv": "MongoDB (TLS)", "postgres": "SQL",
                "postgresql": "SQL", "mysql": "SQL", "kafka": "Kafka", "nats": "NATS"}
KIND_PROTO = {"datastore": "SQL", "cache": "Redis (RESP)", "stream": "Kafka", "queue": "AMQP", "vector-store": "HTTP",
              "object-store": "HTTPS (S3 API)", "llm": "HTTPS", "external": "HTTPS", "idp": "OIDC (HTTPS)",
              "observability": "OTLP / HTTP"}


SECRET_KV_RE = re.compile(r"(?i)\b([\w-]*(?:secret|token|passw|passwd|pwd|apikey|api_key|access_key|private_key|signature|sig|"
                          r"credential)[\w-]*\s*(?:=|:\s+)\s*)"
                          r"(?!\*\*\*)[^\s&;,'\"}]+")


def redact(text):
    """Never copy credentials from a scanned repo: drop user:password@ (URLs and JDBC thin strings)
    and the values of secret-looking keys."""
    text = re.sub(r"//[^@\s'\"]{0,512}@", "//", str(text))
    text = re.sub(r"(?i)(jdbc:oracle:[\w:]*:)[^/@\s]+/[^@\s]+@", r"\1", text)
    return SECRET_KV_RE.sub(r"\1***", text)


def endpoint_label(url):
    """scheme://host[:port] only: paths and query strings can carry tokens."""
    mm = re.match(r"([\w.+-]+:(?:[\w.+-]+:)*)//(?:[^@\s'\"]{0,512}@)?([^/:?#\s@]+)(:\d+)?", url)
    return f"{mm.group(1)}//{mm.group(2)}{mm.group(3) or ''}" if mm else redact(url)[:60]


def sanitize(obj):
    """Final pass over everything written out: no string leaves the scan without redaction."""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return redact(obj) if isinstance(obj, str) and re.search(r"@|[=:]", obj) else obj


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")
    return s or "component"


# ---------------------------------------------------------------- repo access
class Repo:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.files, self.truncated, self._cache = [], False, {}
        self._read = self._cached = 0
        self.budget_hit = False
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and (not d.startswith(".") or d == ".github")
                                 and not os.path.islink(os.path.join(dirpath, d)))
            for f in sorted(filenames):
                p = os.path.join(dirpath, f)
                if os.path.islink(p):
                    continue
                self.files.append(PurePosixPath(os.path.relpath(p, self.root)).as_posix())
                if len(self.files) >= MAX_FILES:
                    self.truncated = True
                    return

    CACHE_BYTES = 64 * 1024 * 1024   # small, often re-read files (manifests, config) are cached up to this
    READ_BUDGET = 512 * 1024 * 1024   # total bytes read per run; past it, files read as empty (reported)

    def text(self, rel):
        if rel in self._cache:
            return self._cache[rel]
        p = self.root / rel
        try:
            st = p.lstat()
            # regular files only: a FIFO or device named package.json would block the scan forever
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES or self._read + st.st_size > self.READ_BUDGET:
                if stat.S_ISREG(st.st_mode) and st.st_size <= MAX_BYTES:
                    self.budget_hit = True
                t = ""
            else:
                with open(p, "rb") as fh:
                    t = fh.read(MAX_BYTES).decode("utf-8", errors="replace")
                self._read += len(t)
        except OSError:
            t = ""
        if self._cached + len(t) <= self.CACHE_BYTES:
            self._cache[rel] = t
            self._cached += len(t)
        return t

    def under(self, d):
        d = "" if d in ("", ".") else d.rstrip("/") + "/"
        return [f for f in self.files if f.startswith(d)]


def parent(rel):
    p = str(PurePosixPath(rel).parent)
    return "" if p == "." else p


def strip_blocks(text, tags):
    """Remove <tag>...</tag> blocks in linear time (a regex with .*? is quadratic on unclosed tags)."""
    for tag in tags:
        text = strip_between(text, f"<{tag}>", f"</{tag}>")
    return text


def strip_between(text, open_t, close_t):
    out, i = [], 0
    while True:
        j = text.find(open_t, i)
        if j < 0:
            out.append(text[i:])
            break
        k = text.find(close_t, j)
        if k < 0:  # unclosed: drop the rest
            out.append(text[i:j])
            break
        out.append(text[i:j])
        i = k + len(close_t)
    return "".join(out)


def dget(d, key):
    """d[key] if it is a mapping, else {} (YAML from the wild can put a list or a scalar anywhere)."""
    v = d.get(key) if isinstance(d, dict) else None
    return v if isinstance(v, dict) else {}


def yaml_docs(text):
    out = []
    try:
        for d in yaml.load_all(text, Loader=YAML_LOADER):
            if isinstance(d, dict) and d.get("kind") == "List" and isinstance(d.get("items"), list):
                out += [i for i in d["items"] if isinstance(i, dict)]
            elif isinstance(d, dict):
                out.append(d)
    except (yaml.YAMLError, RecursionError, ValueError):
        pass
    return out


def line_of(text, idx):
    return text.count("\n", 0, idx) + 1


# ---------------------------------------------------------------- discovery
class Discovery:
    def __init__(self, repo, name, max_children=8):
        self.r, self.name, self.max_children = repo, name, max_children
        self.comps, self.flows, self.notes, self.verify = {}, [], defaultdict(list), []
        self.alias = {}           # hostname/alias -> component id
        self.ports = {}           # published host port -> component id
        self.modules = {}         # module dir -> info
        self.tests, self.sdlc, self.deployment = [], {}, {}
        self._flow_keys = {}

    # ---------- helpers
    def add_comp(self, cid, **kw):
        cid = slug(cid)
        if cid in RESERVED_IDS:  # actors and zones own these ids
            cid = f"{cid}-svc"
        if cid in self.comps:
            c = self.comps[cid]
            for k, v in kw.items():
                if k == "evidence":
                    c["evidence"] = sorted(set(c.get("evidence", [])) | set(v))[:12]
                elif v and not c.get(k):
                    c[k] = v
            return cid
        base = {"id": cid, "name": kw.pop("name", cid), "layer": "backend", "kind": "service", "zone": None,
                "owner": "unassigned", "responsibility": "", "status": "existing", "evidence": []}
        base.update({k: v for k, v in kw.items() if v is not None})
        base["evidence"] = sorted(set(base.get("evidence") or []))[:12]
        self.comps[cid] = base
        return cid

    def add_flow(self, a, b, protocol, evidence, confidence, description="", sync=None, auth=None, encryption=None):
        if not a or not b or a == b or a not in self.all_nodes() or b not in self.all_nodes():
            return
        key = (a, b)
        if key in self._flow_keys:
            f = self._flow_keys[key]
            f["evidence"] = sorted(set(f["evidence"]) | set(evidence))[:8]
            rank = {"high": 3, "medium": 2, "low": 1}
            if rank[confidence] > rank[f["confidence"]]:
                f["confidence"] = confidence
            if description and description not in f["description"]:
                f["description"] = (f["description"] + "; " + description).strip("; ")[:200]
            if auth and (not f.get("auth") or f["auth"].startswith("unknown")):
                f["auth"] = auth
            if encryption and (not f.get("encryption") or f["encryption"].startswith("unknown")):
                f["encryption"] = encryption
            return
        tgt = self.all_nodes()[b]
        if sync is None:
            sync = tgt.get("kind") not in ("queue", "stream")
        f = {"id": None, "from": a, "to": b, "protocol": protocol, "sync": sync,
             "auth": auth or "unknown (verify)", "encryption": encryption or "unknown (verify)",
             "description": description, "confidence": confidence, "evidence": sorted(set(evidence))[:8]}
        self.flows.append(f)
        self._flow_keys[key] = f

    def all_nodes(self):
        return {**self.comps, **getattr(self, "actors", {})}

    # ---------- modules (build manifests)
    def find_modules(self):
        manifests = {"pom.xml": "maven", "build.gradle": "gradle", "build.gradle.kts": "gradle",
                     "package.json": "npm", "pyproject.toml": "python", "setup.py": "python",
                     "requirements.txt": "python", "go.mod": "go", "Cargo.toml": "cargo", "Gemfile": "ruby",
                     "composer.json": "php"}
        for f in self.r.files:
            base = PurePosixPath(f).name
            eco = manifests.get(base) or ("dotnet" if base.endswith(".csproj") else None)
            if not eco:
                continue
            d = parent(f)
            m = self.modules.setdefault(d, {"dir": d, "ecos": set(), "manifests": [], "deps": "", "raw": "", "caps": {}})
            m["ecos"].add(eco)
            m["manifests"].append(f)
            raw = self.r.text(f)
            m["raw"] += "\n" + raw
            m["deps"] += "\n" + dep_text(f, raw)
        # examples, tests, fixtures and docs are not part of the system (unless that is all the repo has)
        skip = {d for d in self.modules if NON_APP_DIR_RE.search(d)}
        if skip and len(skip) < len(self.modules):
            for d in skip:
                self.notes["skipped"].append(f"`{d}`")
                del self.modules[d]
        for d, m in self.modules.items():
            m["src"] = [f for f in self.r.under(d) if PurePosixPath(f).suffix in SOURCE_EXT and not self._in_child_module(f, d)]
            m["aggregator"] = (("<modules>" in m["deps"] or '"workspaces"' in m["deps"] or "include(" in m["deps"]
                                or "include '" in m["deps"]) and len(m["src"]) == 0)
            m["name"] = self._module_name(m)
            m["caps"] = self._capabilities(m)

    def _in_child_module(self, f, d):
        rest = f[len(d) + 1:] if d else f
        parts = rest.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            sub = "/".join(([d] if d else []) + parts[:i])
            if sub in self.modules and sub != d:
                return True
        return False

    def _module_name(self, m):
        csproj = [f for f in m["manifests"] if f.endswith(".csproj")]
        if csproj:
            mm = re.search(r"<AssemblyName>([\w.-]+)</AssemblyName>", m["raw"])
            return mm.group(1) if mm else PurePosixPath(csproj[0]).stem
        t = strip_blocks(m["raw"], ("parent", "dependencies", "dependencyManagement", "build", "profiles",
                                    "pluginManagement", "modules"))
        for pat in (r"<artifactId>([\w.-]+)</artifactId>", r'"name"\s*:\s*"(@?[\w./-]+)"', r'(?m)^name\s*=\s*"([\w.-]+)"',
                    r"(?m)^module\s+([\w./-]+)"):
            mm = re.search(pat, t)
            if mm:
                return mm.group(1).split("/")[-1]
        return PurePosixPath(m["dir"]).name or self.name

    def _capabilities(self, m):
        t = m["deps"]
        caps = {"framework": [], "agent": [], "llm": [], "mcp": [], "store": [], "security": [], "saas": [], "aws": set()}
        FL = re.I | re.M
        for pat, key, label in DEP_MARKERS["framework"]:
            if re.search(pat, t, FL) and key not in [k for k, _ in caps["framework"]]:
                caps["framework"].append((key, label))
        for group in ("agent", "mcp", "security"):
            for pat, label in DEP_MARKERS[group]:
                if re.search(pat, t, FL):
                    caps[group].append(label)
        for group in ("llm", "store"):
            for pat, key, label in DEP_MARKERS[group]:
                if re.search(pat, t, FL):
                    caps[group].append((key, label))
        for pat, sid, label in SAAS:
            if re.search(pat, t, re.I):
                caps["saas"].append((sid, label))
        for svc in re.findall(r"@aws-sdk/client-([\w-]+)|software\.amazon\.awssdk[:</\w>]*?<artifactId>([\w-]+)</artifactId>|"
                              r"awssdk:([\w-]+)", t):
            name = next(x for x in svc if x)
            if name in AWS_SERVICES:
                caps["aws"].add(name)
        if re.search(D("boto3", "aioboto3"), t, re.M) or "aws-sdk" in t:
            for f in m["src"][:400]:
                for svc in re.findall(r"""(?:client|resource)\(\s*['"]([\w-]+)['"]""", self.r.text(f)):
                    if svc in AWS_SERVICES:
                        caps["aws"].add(svc)
        # source-level signals
        src_text = None
        def src():
            nonlocal src_text
            if src_text is None:
                src_text = "\n".join(self.r.text(f) for f in m["src"][:600])
            return src_text
        caps["main"] = bool(re.search(r"@SpringBootApplication|public static void main\(|if __name__ == ['\"]__main__['\"]|"
                                      r"^package main\b|uvicorn\.run|app\.listen\(|createServer\(|FastAPI\(|Flask\(", src(), re.M))
        caps["mcp_server"] = bool(caps["mcp"]) and bool(re.search(r"FastMCP\(|mcp\.server|McpServer|new Server\(|"
                                                                   r"@modelcontextprotocol/(sdk/)?server|McpSyncServer|@Tool\b|"
                                                                   r"@server\.list_tools", src()))
        caps["mcp_client"] = bool(caps["mcp"]) and bool(re.search(r"ClientSession|McpClient|@modelcontextprotocol/sdk/client|"
                                                                   r"stdio_client|streamablehttp_client", src()))
        return caps

    # ---------- deployables: compose, k8s, terraform
    def _compose_services(self, f):
        services = {}
        for doc in yaml_docs(self.r.text(f)):
            sv = doc.get("services")
            if isinstance(sv, list):  # unusual list form: [{name: svc}, ...]
                sv = {k: v for item in sv if isinstance(item, dict) for k, v in item.items()}
            if isinstance(sv, dict):
                services.update({str(k): v for k, v in sv.items() if isinstance(v, dict)})
        return services

    def _resolve_extends(self, f, svc, index, depth=0):
        ext = svc.get("extends")
        if not ext or depth > 4:
            return svc
        ext = {"service": ext} if isinstance(ext, str) else ext if isinstance(ext, dict) else {}
        src = f
        if ext.get("file"):
            src = os.path.normpath(os.path.join(parent(f), str(ext["file"]))).replace("\\", "/")
        base = (index.get(src) or {}).get(str(ext.get("service", "")))
        if not isinstance(base, dict):
            return svc
        base = self._resolve_extends(src, base, index, depth + 1)
        merged = {**base, **{k: v for k, v in svc.items() if k != "extends"}}
        for k in ("environment",):
            if isinstance(base.get(k), dict) and isinstance(svc.get(k), dict):
                merged[k] = {**base[k], **svc[k]}
        return merged

    def read_compose(self):
        files = [f for f in self.r.files if re.search(r"(^|/)(docker-)?compose[\w.-]*\.ya?ml$", f) and not TEST_RE.search(f)]
        index = {f: self._compose_services(f) for f in files}
        for f in files:
            for name, svc in index[f].items():
                svc = self._resolve_extends(f, svc, index)
                image = str(svc.get("image") or "")
                build = svc.get("build")
                ctx = build if isinstance(build, str) else (build or {}).get("context") if isinstance(build, dict) else None
                dockerfile = build.get("dockerfile") if isinstance(build, dict) else None
                module = None
                if ctx is not None:
                    # "context: . / dockerfile: backend/Dockerfile" builds the backend folder from the repo root
                    hint = os.path.join(str(ctx), os.path.dirname(str(dockerfile))) if dockerfile and "/" in str(dockerfile) else str(ctx)
                    module = os.path.normpath(os.path.join(parent(f), hint)).replace("\\", "/")
                    module = "" if module == "." else module
                cid = self.add_comp(name, name=name, evidence=[f])
                c = self.comps[cid]
                labels = svc.get("labels") or []
                labels = [f"{k}={v}" for k, v in labels.items() if isinstance(v, (str, int, float, bool))] \
                    if isinstance(labels, dict) else [str(x) for x in labels if isinstance(x, (str, int, float))] \
                    if isinstance(labels, list) else []
                env_file = svc.get("env_file")
                env_files = env_file if isinstance(env_file, list) else [env_file] if env_file else []
                new = {"file": f, "image": image, "module": module, "env": svc.get("environment"),
                       "depends_on": svc.get("depends_on"), "ports": svc.get("ports") or [],
                       "routed": any(re.match(r"traefik\.(enable=true|http\.routers\.)", lb) for lb in labels),
                       "env_files": [os.path.normpath(os.path.join(parent(f), str(e if isinstance(e, str) else e.get("path", ""))))
                                     .replace("\\", "/") for e in env_files if isinstance(e, (str, dict))],
                       "test_tool": bool(re.search(r"playwright|cypress|selenium|e2e|(^|[-_])tests?($|[-_])", name))}
                old = c.get("_compose")
                if old:  # the same service in several compose files (base + override): merge, don't replace
                    for k in ("image", "module"):
                        new[k] = new[k] or old[k]
                    env_old, env_new = old.get("env"), new.get("env")
                    if isinstance(env_old, dict) and isinstance(env_new, dict):
                        new["env"] = {**env_old, **env_new}
                    elif not env_new:
                        new["env"] = env_old
                    new["ports"] = list(old["ports"]) + [p for p in new["ports"] if p not in old["ports"]]
                    new["env_files"] = sorted(set(old["env_files"]) | set(new["env_files"]))
                    new["routed"] = old["routed"] or new["routed"]
                    new["depends_on"] = new["depends_on"] or old["depends_on"]
                    new["file"] = old["file"]
                cmd = " ".join(map(str, svc.get("command") or [])) if isinstance(svc.get("command"), list) else str(svc.get("command") or "")
                new["job"] = bool(re.search(r"(^|[-_])(is-ready|wait(-for)?|healthcheck|migrat\w*|init|setup|seed|bootstrap)($|[-_])", name)
                                  or re.search(r"pg_isready|wait-for|until\s", cmd))
                c["_compose"] = new
                self.alias[name] = cid
                for p in svc.get("ports") or []:
                    mm = re.match(r"(?:[\d.]+:)?(\d+)(?::\d+)?", str(p).split("/")[0])
                    if mm and ":" in str(p):
                        self.ports[mm.group(1)] = cid
                for key in ("container_name", "hostname"):
                    if svc.get(key):
                        self.alias[str(svc[key])] = cid
        return files

    def read_k8s(self):
        found = []
        for f in self.r.files:
            if not re.search(r"\.ya?ml$", f) or "/templates/" in f or "compose" in f or ".github/" in f:
                continue
            t = self.r.text(f)
            if "apiVersion:" not in t or "kind:" not in t:
                continue
            for doc in yaml_docs(t):
                kind, meta = doc.get("kind"), doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
                name = meta.get("name")
                if name is None or name == "":
                    continue
                name = str(name)
                if kind in ("Deployment", "StatefulSet", "DaemonSet", "CronJob"):
                    spec = dget(doc, "spec")
                    tpl = dget(dget(dget(spec, "jobTemplate"), "spec") if kind == "CronJob" else spec, "template")
                    containers = [c for c in (dget(tpl, "spec").get("containers") or []) if isinstance(c, dict)] \
                        if isinstance(dget(tpl, "spec").get("containers"), list) else []
                    image = str(containers[0].get("image") or "") if containers else ""
                    labels = dget(dget(tpl, "metadata"), "labels")
                    found.append({"name": name, "kind": kind, "image": image, "file": f, "labels": labels,
                                  "env": [e for c in containers if isinstance(c, dict) for e in (c.get("env") or [])]})
                elif kind == "Service":
                    self.alias.setdefault(name, None)
                    spec = dget(doc, "spec")
                    found.append({"name": name, "kind": "Service", "file": f, "selector": dget(spec, "selector"),
                                  "exposed": spec.get("type") in ("LoadBalancer", "NodePort")})
                elif kind == "Ingress":
                    rules = dget(doc, "spec").get("rules")
                    for rule in rules if isinstance(rules, list) else []:
                        paths = dget(dget(rule, "http"), "paths") if isinstance(rule, dict) else []
                        for p in paths if isinstance(paths, list) else []:
                            be = dget(p, "backend")
                            svc = dget(be, "service").get("name") or be.get("serviceName")
                            if svc:
                                found.append({"name": str(svc), "kind": "Ingress", "file": f, "host": rule.get("host")})
        return found

    def read_terraform(self):
        res = []
        for f in self.r.files:
            if not f.endswith(".tf"):
                continue
            t = self.r.text(f)
            end = 0
            for mm in re.finditer(r'resource\s+"([\w]+)"\s+"([\w-]+)"\s*\{', t):
                if mm.start() < end:  # inside the previous block (or after an unclosed one): one pass over the file
                    continue
                rtype, rname = mm.group(1), mm.group(2)
                depth, i = 1, mm.end()
                while i < len(t) and depth:
                    depth += {"{": 1, "}": -1}.get(t[i], 0)
                    i += 1
                end = i
                block = t[mm.end(): i]
                res.append({"type": rtype, "name": rname, "file": f, "line": line_of(t, mm.start()), "block": block})
        return res

    # ---------- build the component list
    def build_components(self):
        compose_files = self.read_compose()
        k8s = self.read_k8s()
        tf = self.read_terraform()
        mapped_modules = set()

        # compose services with a build context -> module
        for cid, c in list(self.comps.items()):
            cm = c.get("_compose")
            if not cm:
                continue
            mod = cm["module"]
            if cm.get("job"):  # init / migration / readiness containers run once: not part of the runtime architecture
                c.update(kind="service", layer="platform", tech=f"one-off job ({cm['image'] or 'built'})",
                         responsibility="Init / migration / readiness job (dev or deploy-time)")
                continue
            if cm["test_tool"]:  # e2e/test runners are dev tooling: they don't own the module they build from
                c.update(kind="service", layer="platform", tech=c.get("tech") or "Test runner",
                         responsibility="End-to-end / integration test runner (dev)")
                continue
            if mod is not None:
                m = self.modules.get(mod) or self._nearest_module(mod)
                if m:
                    mapped_modules.add(m["dir"])
                    self._apply_module(cid, m)
                else:  # built from a folder that is not a code module (e.g. docker/grafana)
                    self._apply_image(cid, f"{cm['image']} {c['name']} {PurePosixPath(mod).name}", cm["file"],
                                      label=f"built from {mod}/")
            elif cm["image"] and any(re.search(pat, cm["image"], re.I) for pat, *_ in IMAGE_KINDS):
                self._apply_image(cid, cm["image"], cm["file"])  # infrastructure image: never a code module
            elif cm["image"]:
                m = self._module_by_image(cm["image"]) or self._module_by_name(c["name"])
                if m and m["dir"] not in mapped_modules:
                    mapped_modules.add(m["dir"])
                    self._apply_module(cid, m)
                    c["tech"] = f"{c['tech']} (image {cm['image']})"[:140]
                else:
                    self._apply_image(cid, cm["image"], cm["file"])

        # k8s workloads not already known
        for w in k8s:
            if w["kind"] in ("Deployment", "StatefulSet", "DaemonSet", "CronJob"):
                cid = self.alias.get(w["name"]) or slug(w["name"])
                existing = cid in self.comps
                cid = self.add_comp(cid, name=w["name"], evidence=[w["file"]])
                self.alias[w["name"]] = cid
                if not existing:
                    m = self._module_by_name(w["name"]) or self._module_by_image(w["image"])
                    if m:
                        mapped_modules.add(m["dir"])
                        self._apply_module(cid, m)
                    elif w["image"]:
                        self._apply_image(cid, w["image"], w["file"])
                if w["kind"] == "CronJob":
                    self.comps[cid]["responsibility"] = self.comps[cid]["responsibility"] or "Scheduled job"
                self.comps[cid]["_k8s_env"] = w.get("env")
                self.comps[cid]["_k8s_file"] = w["file"]
            elif (w["kind"] == "Ingress" or w.get("exposed")) and (self.alias.get(w["name"]) or slug(w["name"])) in self.comps:
                c = self.comps[self.alias.get(w["name"]) or slug(w["name"])]
                c["_exposed"] = True
                c["evidence"] = sorted(set(c["evidence"]) | {w["file"]})
        workloads = [w for w in k8s if w["kind"] in ("Deployment", "StatefulSet", "DaemonSet")]
        for svc in [w for w in k8s if w["kind"] == "Service" and w.get("selector")]:
            for w in workloads:  # a Service selecting a workload: its name is an alias, and LB/NodePort exposes it
                if isinstance(w.get("labels"), dict) and all(w["labels"].get(k) == v for k, v in svc["selector"].items()):
                    wid = self.alias.get(w["name"]) or slug(w["name"])
                    if wid in self.comps:
                        self.alias.setdefault(svc["name"], wid)
                        if svc.get("exposed"):
                            self.comps[wid]["_exposed"] = True
                            self.comps[wid]["evidence"] = sorted(set(self.comps[wid]["evidence"]) | {svc["file"]})[:12]
        if k8s:
            self.deployment["kubernetes"] = f"{len([w for w in k8s if w['kind'] != 'Service'])} workload/ingress objects"

        # remaining app modules
        for d, m in sorted(self.modules.items()):
            if d in mapped_modules or m["aggregator"] or not m["src"]:
                continue
            c0 = m["caps"]
            if d == "" and len(self.modules) > 1 and not (c0["framework"] or c0["agent"] or c0["llm"] or c0["mcp_server"]) \
                    and not any(
                    PurePosixPath(f).name.startswith("Dockerfile") for f in self.r.files if "/" not in f):
                self.notes["libraries"].append("`.` (repository tooling and workspace root)")
                continue
            if not self._is_app(m):
                self.notes["libraries"].append(f"`{d or '.'}` ({m['name']})")
                continue
            cid = self.add_comp(m["name"], name=m["name"], evidence=m["manifests"][:2])
            self._apply_module(cid, m)
            mapped_modules.add(d)

        # nothing found: treat repo root as one component
        if not self.comps:
            src = [f for f in self.r.files if PurePosixPath(f).suffix in SOURCE_EXT]
            if src:
                m = self.modules.get("") or {"dir": "", "ecos": set(), "manifests": [], "deps": "", "src": src,
                                             "aggregator": False, "name": self.name}
                m.setdefault("caps", self._capabilities(m))
                cid = self.add_comp(self.name, name=self.name, evidence=(m["manifests"] or src)[:3])
                self._apply_module(cid, m)

        # terraform resources
        relevant = []
        for res in tf:
            match = next(((k, lbl) for pre, k, lbl in TF_KINDS if res["type"].startswith(pre)), None)
            if match and not res["type"].endswith(("_policy", "_attachment", "_notification", "_public_access_block",
                                                   "_versioning", "_lifecycle_configuration", "_server_side_encryption_configuration",
                                                   "_ownership_controls", "_acl", "_listener", "_target_group", "_rule")):
                relevant.append((res, match))
        if len(relevant) > 60:
            self.notes["lld"].append(f"Terraform: {len(relevant) - 60} more resources not drawn")
        for res, (kind, label) in relevant[:60]:
            rid = slug(res["name"])
            if rid in self.comps or rid in RESERVED_IDS:
                rid = slug(f"{res['name']}-{res['type'].split('_', 1)[-1]}")
            cid = self.add_comp(rid,
                                name=f"{res['name']} ({label})", kind=kind, tech=label,
                                layer="data" if kind in DATA_KINDS else "cloud",
                                responsibility=f"Terraform-managed {label}", evidence=[f"{res['file']}#L{res['line']}"])
            c = self.comps[cid]
            b = res["block"]
            if kind in DATA_KINDS:
                if re.search(r"storage_encrypted\s*=\s*true|kms_key_id|server_side_encryption", b):
                    c["encryption_at_rest"] = "enabled (Terraform)"
                mm = re.search(r"backup_retention_period\s*=\s*(\d+)", b)
                if mm:
                    c["backup"] = f"automated backups, {mm.group(1)} days (Terraform)"
                if res["type"] == "aws_s3_bucket":
                    ref = f"aws_s3_bucket.{res['name']}"
                    if any(r2["type"] == "aws_s3_bucket_server_side_encryption_configuration" and ref in r2["block"] for r2 in tf):
                        c["encryption_at_rest"] = "SSE configured (Terraform)"
                    if any(r2["type"] == "aws_s3_bucket_versioning" and ref in r2["block"] for r2 in tf):
                        c["backup"] = "versioning enabled (Terraform)"
            self.alias.setdefault(res["name"], cid)
        if tf:
            self.deployment["iac"] = f"Terraform: {len(tf)} resources in {len({r['file'] for r in tf})} files"
        if compose_files:
            self.deployment["local_topology"] = f"docker-compose: {', '.join(compose_files[:3])}"

        # aliases for modules: names, spring.application.name, package names
        for cid, c in self.comps.items():
            self.alias.setdefault(c["name"], cid)
            for an in c.get("_aliases", []):
                self.alias.setdefault(an, cid)

    def _nearest_module(self, d):
        cands = [m for md, m in self.modules.items() if d == md or d.startswith(md + "/") or md.startswith(d + "/")]
        return min(cands, key=lambda m: abs(len(m["dir"]) - len(d))) if cands else None

    def _module_by_name(self, name):
        n = slug(name)
        cands = [m for m in self.modules.values() if not m["aggregator"] and m["src"]]
        for test in (lambda a: a == n, lambda a: a.endswith("-" + n) or n.endswith("-" + a)):
            for m in cands:
                if any(test(x) for x in (slug(m["name"]), slug(PurePosixPath(m["dir"]).name)) if x):
                    return m
        return None

    def _module_by_image(self, image):
        base = image.split("/")[-1].split(":")[0] if image else ""
        return self._module_by_name(base) if base else None

    def _is_app(self, m):
        c = m["caps"]
        fw = {k for k, _ in c["framework"]}
        files = self.r.under(m["dir"])
        has_docker = any(PurePosixPath(f).name.startswith("Dockerfile") for f in files)
        names = {PurePosixPath(f).name for f in files}
        vite_lib = any(re.search(r"\blib\s*:\s*\{", self.r.text(f)) for f in files if PurePosixPath(f).name.startswith("vite.config"))
        ui_app = bool(fw & {"react", "vue", "svelte"}) and not vite_lib and (
            any(n.startswith(("next.config", "vite.config", "nuxt.config", "angular.json", "svelte.config")) for n in names)
            or "index.html" in names or re.search(r'"(dev|start)"\s*:\s*"[^"]*(next|vite|react-scripts|webpack serve|nuxt|ng serve)',
                                                  m["deps"]))
        return bool(c["main"] or has_docker or (fw - {"react", "vue", "svelte"}) or c["mcp_server"] or ui_app)

    def _apply_image(self, cid, image, evidence_file, label=None):
        c = self.comps[cid]
        for pat, kind, layer, tech in IMAGE_KINDS:
            if re.search(pat, image, re.I):
                c.update(kind=kind, layer=layer, tech=f"{tech} ({label or image.strip()})")
                c["responsibility"] = c["responsibility"] or {"datastore": "Data store", "cache": "Cache",
                                                              "stream": "Event streaming", "queue": "Message broker",
                                                              "gateway": "Ingress / routing"}.get(kind, tech)
                return
        c["tech"] = c.get("tech") or f"container image {image}"
        c["responsibility"] = c["responsibility"] or f"Runs image {image}"

    def _apply_module(self, cid, m):
        c = self.comps[cid]
        caps = m["caps"]
        c["_module"] = m["dir"]
        c["evidence"] = sorted(set(c["evidence"]) | set(m["manifests"][:2]))
        fw = [lbl for _, lbl in caps["framework"]]
        keys = {k for k, _ in caps["framework"]}
        lang = self._language(m)
        tech = ", ".join(x for x in [lang, *dict.fromkeys(fw)] if x)
        if caps["agent"]:
            tech += f"; agents: {', '.join(dict.fromkeys(caps['agent']))}"
        c["tech"] = tech[:120] or c.get("tech") or "unknown"
        if keys & {"next", "nuxt", "angular", "svelte", "vue", "react", "electron"} and not keys & {"express", "fastify", "nest", "spring", "fastapi", "django", "flask"}:
            c.update(kind="ui", layer="frontend", responsibility=c["responsibility"] or "User interface")
        elif "gateway" in keys:
            c.update(kind="gateway", layer="backend", responsibility="API gateway / routing")
        elif keys & {"config-server", "discovery", "admin"}:
            c.update(kind="service", layer="platform",
                     responsibility={"config-server": "Central configuration server", "discovery": "Service discovery registry",
                                     "admin": "Admin / monitoring console"}[next(iter(keys & {"config-server", "discovery", "admin"}))])
        elif caps["mcp_server"]:
            c.update(kind="mcp-server", layer="agent", responsibility=c["responsibility"] or "Exposes tools to AI clients over MCP")
        elif caps["agent"]:
            c.update(kind="agent", layer="agent", responsibility=c["responsibility"] or "AI agent", autonomy="unknown (verify)")
        elif caps["llm"] and not caps["main"]:
            c.update(kind="service", layer="agent")
        else:
            c["kind"] = c["kind"] if c["kind"] not in ("service",) else "service"
            c["responsibility"] = c["responsibility"] or "Application service"
        if caps["security"]:
            c["_security"] = sorted(set(caps["security"]))
        if caps["llm"] and c["kind"] not in ("agent", "mcp-server"):
            c["layer"] = "agent" if c["layer"] == "backend" else c["layer"]
        # aliases from config
        aliases = {m["name"], PurePosixPath(m["dir"]).name} - {""}
        for f in self._config_files(m["dir"]):
            mm = re.search(r"spring\.application\.name\s*[=:]\s*([\w.-]+)|application:\s*\n\s+name:\s*([\w.-]+)", self.r.text(f))
            if mm:
                aliases.add(mm.group(1) or mm.group(2))
        c["_aliases"] = sorted(aliases)
        if any(k in {"embedded"} for k, _ in caps["store"]):
            c["data_note"] = "embedded database (H2/HSQLDB/SQLite) found in dependencies"

    def _language(self, m):
        src = [f for f in m["src"] if not re.search(r"(^|/)(static|public|assets|webapp|resources)/", f)] or m["src"]
        exts = Counter(PurePosixPath(f).suffix for f in src)
        if m["ecos"] & {"maven", "gradle"} and (exts[".java"] or exts[".kt"]):
            exts = Counter({e: n for e, n in exts.items() if e in (".java", ".kt", ".scala")})
        names = {".java": "Java", ".kt": "Kotlin", ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript",
                 ".js": "JavaScript", ".jsx": "JavaScript", ".go": "Go", ".cs": "C#", ".rb": "Ruby", ".php": "PHP",
                 ".rs": "Rust", ".scala": "Scala", ".mjs": "JavaScript"}
        top = [names[e] for e, _ in exts.most_common() if e in names]
        lang = top[0] if top else ""
        jv = re.search(r"<java\.version>([\d.]+)</java\.version>|languageVersion\s*=\s*JavaLanguageVersion\.of\((\d+)\)|"
                       r"sourceCompatibility\s*=\s*['\"]?(?:JavaVersion\.VERSION_)?([\d._]+)", m["deps"])
        if lang == "Java" and jv:
            lang += " " + next(x for x in jv.groups() if x).replace("_", ".")
        sb = re.search(r"spring-boot-starter-parent</artifactId>\s*<version>([\d.]+)|org\.springframework\.boot['\"]?\)?\s*version\s*['\"]([\d.]+)",
                       m["deps"])
        if sb:
            lang += f" · Spring Boot {next(x for x in sb.groups() if x)}"
        return lang

    def _config_files(self, d):
        return [f for f in self.r.under(d) if CONFIG_RE.search(f) and not self._in_child_module(f, d)][:40]

    # ---------- external dependencies (datastores, LLMs, SaaS, AWS)
    def add_dependency_components(self):
        by_kind_tech = defaultdict(list)
        for cid, c in self.comps.items():
            if c["kind"] in DATA_KINDS:
                by_kind_tech[(c.get("tech") or "").split(" (")[0]].append(cid)
        for cid, c in list(self.comps.items()):
            m = self.modules.get(c.get("_module"))
            if not m:
                continue
            caps = m["caps"]
            ev = m["manifests"][:1]
            store_map = {"postgres": ("PostgreSQL", "datastore"), "mysql": ("MySQL", "datastore"), "mongo": ("MongoDB", "datastore"),
                         "redis": ("Redis", "cache"), "kafka": ("Kafka", "stream"), "rabbitmq": ("RabbitMQ", "queue"),
                         "elasticsearch": ("Elasticsearch/OpenSearch", "datastore"), "vector": ("Vector DB", "vector-store")}
            for key, label in caps["store"]:
                if key not in store_map:
                    continue
                tech, kind = store_map[key]
                targets = by_kind_tech.get(tech, [])
                if len(targets) == 1:
                    self._pending_dep_flows.append((cid, targets[0], ev, "medium", f"{label} client library"))
                elif not targets:
                    tid = self.add_comp(slug(tech), name=tech, kind=kind, layer="data", tech=tech,
                                        responsibility=f"{tech} (inferred from client libraries; location not found in repo)",
                                        evidence=ev, status="unverified")
                    by_kind_tech[tech] = [tid]
                    self._pending_dep_flows.append((cid, tid, ev, "medium", f"{label} client library"))
                    self.verify.append(f"`{tid}`: {tech} is used by `{cid}` but no deployment of it was found. Where does it run?")
                else:
                    self.verify.append(f"`{cid}` uses {tech} and there are several candidates ({', '.join(targets)}): "
                                       "the connection config did not say which.")
            for key, label in caps["llm"]:
                ev2 = ev + self._grep_files(m, r"anthropic|openai|genai|mistral|cohere|ollama", 2)
                tid = self.add_comp(f"llm-{key}", name=label, kind="llm", layer="agent", tech=label,
                                    responsibility="Model inference (external provider)" if key != "ollama" else "Self-hosted model inference",
                                    evidence=ev2)
                self._pending_dep_flows.append((cid, tid, ev2, "high", f"{label} SDK"))
            for sid, label in caps["saas"]:
                tid = self.add_comp(f"saas-{sid}", name=label, kind="external", layer="cloud", tech=label,
                                    responsibility=f"Third-party service: {label}", evidence=ev)
                self._pending_dep_flows.append((cid, tid, ev, "medium", f"{label} SDK"))
            for svc in sorted(caps["aws"]):
                kind, label = AWS_SERVICES[svc]
                existing = [t for t, cc in self.comps.items() if (cc.get("tech") or "") == label]
                tid = existing[0] if existing else self.add_comp(f"aws-{svc}", name=label, kind=kind,
                                                                  layer="data" if kind in DATA_KINDS else "cloud", tech=label,
                                                                  responsibility=f"{label} (AWS SDK usage)", evidence=ev)
                self._pending_dep_flows.append((cid, tid, ev, "high" if existing else "medium", f"AWS SDK: {svc}"))

    def _grep_files(self, m, pat, n):
        out = []
        for f in m["src"][:800]:
            if re.search(r"(?m)^\s*(import|from|const|require|using)\b.*(" + pat + ")", self.r.text(f), re.I):
                out.append(f)
                if len(out) >= n:
                    break
        return out

    # ---------- zones and actors
    def assign_zones(self):
        self.actors = {}
        for c in self.comps.values():
            k = c["kind"]
            if k in ("llm", "external") or c["id"].startswith(("saas-",)):
                c["zone"] = "external"
            elif k in ("ui", "gateway", "cdn", "waf") and c["layer"] != "platform":
                c["zone"] = "edge"
            elif k in DATA_KINDS:
                c["zone"] = "data"
            else:
                c["zone"] = "app"
        deployed = lambda c: bool(c.get("_compose") or c.get("_k8s_file") or c.get("_exposed"))  # noqa: E731
        ui_all = [c for c in self.comps.values() if c["kind"] == "ui" and c["layer"] == "frontend"]
        ui = [c["id"] for c in ui_all if deployed(c)] or [c["id"] for c in ui_all]
        gw = [c["id"] for c in self.comps.values() if c["kind"] in ("gateway", "cdn") and c["zone"] == "edge"]
        routed = [c["id"] for c in self.comps.values() if c.get("_compose", {}).get("routed")]
        if gw and routed:
            ui = []  # traffic enters through the gateway, which routes to the UI and APIs
        self._routes = [(g, r) for g in gw if self.comps[g].get("_compose") for r in routed if r != g]
        exposed = [c["id"] for c in self.comps.values() if c.get("_exposed")]
        entry = ui or gw or exposed or [c["id"] for c in self.comps.values()
                                        if c.get("_compose") and c["_compose"]["ports"] and c["kind"] in ("service", "agent")][:3]
        if entry:
            self.actors["user"] = {"id": "user", "name": "User", "type": "person", "zone": "internet"}
        if any(c["kind"] == "mcp-server" for c in self.comps.values()):
            self.actors["ai-client"] = {"id": "ai-client", "name": "AI client (MCP host)", "type": "external-system",
                                        "zone": "external"}
        self._entry = entry

    # ---------- flows
    def discover_flows(self):
        alias = {k: v for k, v in self.alias.items() if v}
        alias_lc = {k.lower(): v for k, v in alias.items()}
        for cid, c in list(self.comps.items()):
            texts = []  # (file, text, text_is_the_file)
            cm = c.get("_compose")
            for ef in (cm or {}).get("env_files", []):
                if ef in self.r.files:
                    texts.append((ef, self.r.text(ef), True))
            if cm and cm.get("env"):
                env = cm["env"]
                env_text = "\n".join(f"{k}={v}" for k, v in env.items() if isinstance(v, (str, int, float, bool))) \
                    if isinstance(env, dict) else "\n".join(str(e) for e in env if isinstance(e, (str, int, float))) \
                    if isinstance(env, list) else ""
                texts.append((cm["file"], env_text, False))
            if c.get("_k8s_env"):
                texts.append((c["_k8s_file"], "\n".join(f"{e.get('name')}={e.get('value', '')}" for e in c["_k8s_env"]
                                                      if isinstance(e, dict) and isinstance(e.get("value", ""), (str, int, float))),
                               False))
            mdir = c.get("_module")
            if mdir is not None and mdir in self.modules:
                m = self.modules[mdir]
                for f in self._config_files(mdir):
                    texts.append((f, self.r.text(f), True))
                for f in [x for x in m["src"] if not TEST_RE.search(x)][:1500]:
                    texts.append((f, self.r.text(f), True))
            for f, t, real in texts:
                t = strip_comments(t, f) if real else t
                ev = (lambda i, f=f, t=t, real=real: f"{f}#L{line_of(t, i)}" if real else f)
                is_config = not real or bool(CONFIG_RE.search(f))
                if is_config:  # "<service>:<port>" without a scheme, e.g. PRODUCT_CATALOG_SERVICE_ADDR=catalog:3550
                    for mm in re.finditer(r"(?<![\w./@:-])([A-Za-z][\w.-]*):(\d{2,5})\b", t):
                        tid = self._resolve(mm.group(1), mm.group(2), alias_lc)
                        if tid and tid != cid and mm.group(1).lower() not in ("localhost", "127.0.0.1"):
                            tk = self.comps[tid]["kind"]
                            proto = KIND_PROTO.get(tk) or ("gRPC" if self._speaks_grpc(tid) else "TCP (verify protocol)")
                            self.add_flow(cid, tid, proto, [ev(mm.start())], "high" if real else "medium",
                                          f"configured address {mm.group(1)}:{mm.group(2)}")
                for mm in URL_RE.finditer(t):
                    scheme, host, port = mm.group(1).lower(), mm.group(2), mm.group(3)
                    tid = self._resolve(host, port, alias_lc)
                    if tid and tid != cid:
                        self._flow_from_ref(cid, tid, SCHEME_PROTO.get(scheme, scheme.upper()), ev(mm.start()), t, mm, scheme)
                for mm in JDBC_RE.finditer(t):
                    tid = self._resolve(mm.group(2), mm.group(3), alias_lc)
                    if tid and tid != cid:
                        self._flow_from_ref(cid, tid, f"SQL (JDBC {mm.group(1)})", ev(mm.start()), t, mm, "jdbc")
                for mm in HOSTPORT_RE.finditer(t):
                    tid = self._resolve(mm.group(1), mm.group(2), alias_lc)
                    if tid and tid != cid:
                        tk = self.comps[tid]["kind"]
                        self._flow_from_ref(cid, tid, KIND_PROTO.get(tk, "TCP"), ev(mm.start()), t, mm, "tcp")
                for mm in FEIGN_RE.finditer(t):
                    tid = alias_lc.get(mm.group(1).lower())
                    if tid and tid != cid:
                        self.add_flow(cid, tid, "HTTP (Feign client)", [ev(mm.start())], "high", "declarative REST client")
                # localhost:PORT (frontend dev proxies, env)
                for mm in re.finditer(r"localhost:(\d{2,5})", t if is_config else ""):
                    tid = self.ports.get(mm.group(1))
                    if tid and tid != cid and (c["kind"] == "ui" or CONFIG_RE.search(f)):
                        self.add_flow(cid, tid, "HTTP", [ev(mm.start())], "low",
                                      f"localhost:{mm.group(1)} maps to {tid}'s published port", encryption="none (plain HTTP)")
            # compose depends_on
            if cm and cm.get("depends_on"):
                deps = cm["depends_on"] if isinstance(cm["depends_on"], list) else list(cm["depends_on"].keys())
                for d in deps:
                    tid = alias.get(str(d))
                    if tid and (cid, tid) not in self._flow_keys:
                        tk = self.comps[tid]["kind"]
                        self.add_flow(cid, tid, KIND_PROTO.get(tk, "HTTP"), [cm["file"]], "low", "compose depends_on")
        for a, b, ev, conf, desc in self._pending_dep_flows:
            proto = KIND_PROTO.get(self.comps[b]["kind"], "HTTPS")
            enc = "TLS (provider API)" if self.comps[b]["kind"] in ("llm", "external") and not b.startswith("llm-ollama") else None
            auth = "API key (verify storage)" if self.comps[b]["kind"] in ("llm", "external") and not b.startswith("llm-ollama") else None
            self.add_flow(a, b, proto, ev, conf, desc, auth=auth, encryption=enc)
        # messaging listeners / producers
        self._messaging_flows()
        # reverse-proxy routes declared with labels (Traefik)
        for g, r in getattr(self, "_routes", []):
            self.add_flow(g, r, "HTTP (routed)", [self.comps[r]["_compose"]["file"]], "high", "reverse-proxy route (labels)")
        # actors
        for e in self._entry:
            self.add_flow("user", e, "HTTPS", self.comps[e]["evidence"][:1], "low", "entry point (inferred)")
        for c in self.comps.values():
            if c["kind"] == "mcp-server":
                self.add_flow("ai-client", c["id"], "MCP", c["evidence"][:1], "medium", "MCP tool calls")

    def _speaks_grpc(self, cid):
        c = self.comps.get(cid) or {}
        if any(i.get("style") == "grpc" for i in c.get("interfaces", [])):
            return True
        key = re.sub(r"[^a-z0-9]", "", c.get("name", "").lower())
        if not hasattr(self, "_proto_services"):
            self._proto_services = {re.sub(r"[^a-z0-9]", "", n.lower()) for f in self.r.files if f.endswith(".proto")
                                    for n in re.findall(r"service\s+(\w+)\s*\{", self.r.text(f))}
        return bool(key) and any(key == p or key.startswith(p) or p.startswith(key) for p in self._proto_services)

    def _resolve(self, host, port, alias_lc):
        h = host.lower()
        if h in ("localhost", "127.0.0.1", "0.0.0.0"):  # noqa: S104 (hostname comparison, not a bind)
            return self.ports.get(port) if port else None
        if h in alias_lc:
            return alias_lc[h]
        # service.namespace.svc.cluster.local, name.internal, name.local -> name
        if re.search(r"\.(svc(\.cluster\.local)?|cluster\.local|internal|local|consul)$", h):
            return alias_lc.get(h.split(".")[0])
        return None

    def _flow_from_ref(self, a, b, proto, evidence, t, mm, scheme):
        window = t[max(0, mm.start() - 400): mm.end() + 400]
        auth = None
        if re.search(r"(?i)password|passwd|_PASS\b|secret|credentials|@[^/\s]+:[^@\s]+@", window) and self.comps[b]["kind"] in DATA_KINDS:
            auth = "username/password (from config)"
        elif scheme in ("lb",) or "Feign" in proto:
            auth = None
        enc = None
        url = mm.group(0)
        if scheme in ("https", "wss", "rediss", "amqps", "mongodb+srv") or re.search(r"sslmode=(require|verify)|ssl=true|useSSL=true", window):
            enc = "TLS (configured)"
        elif scheme in ("http", "ws") or (scheme in ("jdbc", "postgres", "postgresql", "mysql", "redis", "amqp") and not re.search(r"ssl", window, re.I)):
            enc = "none (plain " + ("HTTP" if scheme in ("http", "ws") else "connection") + " in config)"
        local = mm.group(2).lower() in ("localhost", "127.0.0.1", "0.0.0.0")  # noqa: S104
        conf = "low" if local else "high" if "#L" in evidence else "medium"
        self.add_flow(a, b, proto, [evidence], conf, f"configured endpoint {endpoint_label(url)}", auth=auth, encryption=enc)

    def _messaging_flows(self):
        brokers = {k: [c["id"] for c in self.comps.values() if (c.get("tech") or "").startswith(k)] for k in ("Kafka", "RabbitMQ")}
        pats = [
            (r"@KafkaListener\([^)]*topics\s*=\s*\{?\s*\"([\w.${}-]+)\"", "Kafka", "consumes"),
            (r"kafkaTemplate\.send\(\s*\"([\w.-]+)\"", "Kafka", "produces"),
            (r"@RabbitListener\([^)]*queues\s*=\s*\{?\s*\"([\w.-]+)\"", "RabbitMQ", "consumes"),
            (r"\.subscribe\(\s*\{\s*topics?:\s*\[?['\"]([\w.-]+)", "Kafka", "consumes"),
            (r"KafkaConsumer\(\s*['\"]([\w.-]+)", "Kafka", "consumes"),
        ]
        for cid, c in self.comps.items():
            m = self.modules.get(c.get("_module"))
            if not m:
                continue
            for f in [x for x in m["src"] if not TEST_RE.search(x)][:1500]:
                t = self.r.text(f)
                for pat, broker, direction in pats:
                    for mm in re.finditer(pat, t):
                        targets = brokers.get(broker) or []
                        if len(targets) != 1:
                            continue
                        b = targets[0]
                        a, z = (cid, b) if direction == "produces" else (b, cid)
                        self.add_flow(a, z, broker, [f"{f}#L{line_of(t, mm.start())}"], "high",
                                      f"topic/queue '{mm.group(1)}' ({direction})", sync=False)

    # ---------- LLD: packages inside each app component
    def build_children(self):
        for cid, c in list(self.comps.items()):
            m = self.modules.get(c.get("_module"))
            if not m or not m["src"]:
                continue
            groups = self._package_groups(m)
            if c["kind"] == "mcp-server":
                self._mcp_tools(cid, m)
            if len(groups) < 2:
                self._interfaces(cid, m["src"])
                continue
            ranked = sorted(groups.items(), key=lambda kv: -len(kv[1]))
            keep = ranked[: self.max_children]
            child_of_file = {}
            for g, files in keep:
                label = "core" if g == "(root)" else g
                ch = self.add_comp(f"{cid}-{label}", name=label, parent=cid, layer=c["layer"],
                                   kind=self._child_kind(g, files), zone=c["zone"], owner=c["owner"],
                                   tech=c["tech"].split(";")[0], responsibility=f"{len(files)} source files",
                                   evidence=sorted(files)[:4])
                self._interfaces(ch, files)
                for f in files:
                    child_of_file[f] = ch
            if len(ranked) > len(keep):
                self.notes["lld"].append(f"`{cid}`: {len(ranked) - len(keep)} smaller packages not shown "
                                         f"({', '.join(g for g, _ in ranked[len(keep):][:6])})")
            self._import_flows(m, groups, child_of_file, keep)
            ifs = [i for ch in self.comps.values() if ch.get("parent") == cid for i in ch.get("interfaces", [])]
            if ifs:
                c["interfaces"] = ifs[:15]

    def _package_groups(self, m):
        groups = defaultdict(list)
        self._java_base = ""
        java = [f for f in m["src"] if f.endswith((".java", ".kt")) and "/test/" not in f]
        if java:
            pkgs = {}
            for f in java:
                mm = re.search(r"(?m)^\s*package\s+([\w.]+)", self.r.text(f))
                if mm:
                    pkgs[f] = mm.group(1).split(".")
            if pkgs:
                common = os.path.commonprefix(list(pkgs.values()))
                for f, p in pkgs.items():
                    groups[p[len(common)] if len(p) > len(common) else "(root)"].append(f)
                self._java_base = ".".join(common)
                return dict(groups)
        rest = [f for f in m["src"] if not re.search(r"(^|/)(tests?|__tests__|spec)/|\.(test|spec)\.\w+$|(^|/)test_[^/]+\.py$", f)]
        base = (m["dir"] + "/") if m["dir"] else ""
        rels = [f[len(base):] for f in rest]
        prefixes = ["src/", "app/", "lib/", "internal/", "pkg/", "cmd/"]
        for f, rel in zip(rest, rels, strict=True):
            parts = rel.split("/")
            if len(parts) > 1 and parts[0] + "/" in prefixes and len(parts) > 2:
                parts = parts[1:]
            key = parts[0] if len(parts) > 1 else "(root)"
            groups[key].append(f)
        if len(groups) == 1:  # single top-level package: go one level deeper
            (only, files), = groups.items()
            deeper = defaultdict(list)
            for f in files:
                rel = f[len(base):].split("/")
                idx = rel.index(only) if only in rel else 0
                key = rel[idx + 1] if len(rel) > idx + 2 else "(root)"
                deeper[key].append(f)
            if len(deeper) > 1:
                return dict(deeper)
        return dict(groups)

    def _child_kind(self, g, files):
        g = g.lower()
        if re.search(r"web|controller|api|rest|route|handler|endpoint|resource|graphql|pages|views", g):
            return "service"
        if re.search(r"repo|dao|persist|db|model|entity|domain|schema|migration", g):
            return "service"
        if re.search(r"ui|component|screen|app$", g):
            return "ui"
        return "service"

    def _interfaces(self, cid, files):
        found = []
        for f in [x for x in files if not TEST_RE.search(x)][:600]:
            t = self.r.text(f)
            if not t:
                continue
            if f.endswith((".java", ".kt")) and ("Mapping" in t or "@Path" in t):
                base = re.search(r"@RequestMapping\(\s*(?:value\s*=\s*|path\s*=\s*)?\"([^\"]*)\"", t)
                prefix = base.group(1) if base and base.start() < (t.find("class ") if "class " in t else 10**9) else ""
                for mm in re.finditer(r"@(Get|Post|Put|Delete|Patch)Mapping(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?\{?\s*\"([^\"]*)\")?", t):
                    path = "/".join(x.strip("/") for x in (prefix, mm.group(2) or "") if x.strip("/"))
                    found.append((f"{mm.group(1).upper()} /{path}", "rest", f, line_of(t, mm.start())))
            elif f.endswith(".py"):
                for mm in re.finditer(r"@\w+\.(get|post|put|delete|patch|route|websocket)\(\s*[\"']([^\"']+)", t):
                    found.append((f"{mm.group(1).upper().replace('ROUTE', 'ANY')} {mm.group(2)}", "rest", f, line_of(t, mm.start())))
            elif f.endswith((".ts", ".js", ".mjs", ".tsx")):
                for mm in re.finditer(r"\b(?:app|router|server|fastify|api)\.(get|post|put|delete|patch)\(\s*['\"`]([^'\"`]+)", t):
                    found.append((f"{mm.group(1).upper()} {mm.group(2)}", "rest", f, line_of(t, mm.start())))
                if re.search(r"(^|/)app/(.+/)?route\.(t|j)sx?$", f):
                    route = "/" + re.sub(r"(^|/)(src/)?app/|/?route\.\w+$", "", f.split("/app/", 1)[-1] if "/app/" in f else "")
                    found.append((f"ROUTE {route or '/'}", "rest", f, 1))
                if re.search(r"(^|/)pages/api/", f):
                    found.append(("API /api/" + f.split("pages/api/", 1)[1].rsplit(".", 1)[0], "rest", f, 1))
            elif f.endswith(".go"):
                for mm in re.finditer(r"\.(GET|POST|PUT|DELETE|PATCH|HandleFunc|Handle)\(\s*\"([^\"]+)\"", t):
                    found.append((f"{mm.group(1).upper().replace('HANDLEFUNC', 'ANY').replace('HANDLE', 'ANY')} {mm.group(2)}", "rest", f, line_of(t, mm.start())))
        if found:
            seen, out = set(), []
            for name, style, f, ln in found:
                if name not in seen:
                    seen.add(name)
                    out.append({"name": name, "style": style, "contract": f"{f}#L{ln}"})
            self.comps[cid]["interfaces"] = out[:15]

    def _mcp_tools(self, cid, m):
        tools = []
        for f in m["src"][:800]:
            t = self.r.text(f)
            for mm in re.finditer(r"@(?:\w+\.)?tool\([^)]*\)\s*\n\s*(?:async\s+)?def\s+(\w+)", t):
                tools.append((mm.group(1), f, line_of(t, mm.start())))
            for mm in re.finditer(r"\.(?:tool|registerTool)\(\s*['\"]([\w.-]+)['\"]", t):
                tools.append((mm.group(1), f, line_of(t, mm.start())))
            for mm in re.finditer(r"\bTool\(\s*name\s*=\s*['\"]([\w.-]+)['\"]", t):
                tools.append((mm.group(1), f, line_of(t, mm.start())))
            for mm in re.finditer(r"@Tool\([^)]*\)\s*(?:public\s+)?[\w<>,\s]+\s+(\w+)\(", t):
                tools.append((mm.group(1), f, line_of(t, mm.start())))
        seen = set()
        for name, f, ln in tools[:15]:
            if name in seen:
                continue
            seen.add(name)
            irreversible = re.search(r"(?i)\b(delete|drop|remove|send|pay|charge|transfer|deploy|write|update|create)", name)
            self.add_comp(f"{cid}-tool-{name}", name=name, parent=cid, kind="tool", layer="agent",
                          zone=self.comps[cid]["zone"], owner=self.comps[cid]["owner"], tech="MCP tool",
                          responsibility=f"MCP tool `{name}`", evidence=[f"{f}#L{ln}"],
                          side_effects="unknown (verify)",
                          interfaces=[{"name": f"{name}(...)", "style": "mcp-tool", "contract": f"{f}#L{ln}"}])
            if irreversible:
                self.verify.append(f"MCP tool `{name}` (`{cid}`) sounds like it changes state: confirm side_effects and "
                                   "whether a human approves it.")

    def _import_flows(self, m, groups, child_of_file, keep):
        kept = {g for g, _ in keep}
        counts, evidence = Counter(), defaultdict(list)
        base = getattr(self, "_java_base", "")
        for g, files in groups.items():
            if g not in kept:
                continue
            for f in files:
                t = self.r.text(f)
                targets = set()
                if f.endswith((".java", ".kt")) and base:
                    for mm in re.finditer(r"(?m)^\s*import\s+(?:static\s+)?" + re.escape(base) + r"\.(\w+)", t):
                        targets.add(mm.group(1))
                elif f.endswith(".py"):
                    for mm in re.finditer(r"(?m)^\s*(?:from|import)\s+(\.{0,3})([\w.]*)", t):
                        for part in mm.group(2).split("."):
                            if part in kept:
                                targets.add(part)
                                break
                else:
                    for mm in re.finditer(r"""(?:from|import|require\()\s*['"]((?:\.{1,2}/|@/|~/|src/)[^'"]+)['"]""", t):
                        for part in mm.group(1).split("/"):
                            if part in kept:
                                targets.add(part)
                                break
                for tg in targets - {g}:
                    if tg in kept:
                        counts[(g, tg)] += 1
                        if len(evidence[(g, tg)]) < 3:
                            evidence[(g, tg)].append(f)
        owner = child_of_file
        for (g, tg), n in counts.most_common(40):
            a = owner.get(groups[g][0]) if groups.get(g) else None
            b = owner.get(groups[tg][0]) if groups.get(tg) else None
            if a and b:
                self.add_flow(a, b, "in-process call", evidence[(g, tg)], "high", f"{n} import{'s' if n > 1 else ''}",
                              sync=True, auth="n/a (in-process)", encryption="n/a (in-process)")

    # ---------- contracts, tests, CI
    def contracts(self):
        for f in self.r.files:
            low = f.lower()
            t = None
            if re.search(r"(openapi|swagger)[\w.-]*\.(ya?ml|json)$", low):
                t = self.r.text(f)
                if not re.search(r"\b(openapi|swagger)\s*[\"']?\s*:", t):
                    continue
                style = "rest"
            elif re.search(r"asyncapi[\w.-]*\.(ya?ml|json)$", low):
                t, style = self.r.text(f), "event"
            elif low.endswith(".proto"):
                t, style = self.r.text(f), "grpc"
            else:
                continue
            owner = self._owner_of_file(f)
            if not owner:
                continue
            c = self.comps[owner]
            entries = []
            if style == "grpc":
                for svc in re.finditer(r"service\s+(\w+)\s*\{([^}]*)\}", t, re.S):
                    for rpc in re.findall(r"rpc\s+(\w+)", svc.group(2))[:8]:
                        entries.append({"name": f"{svc.group(1)}.{rpc}", "style": "grpc", "contract": f})
            else:
                doc = None
                try:
                    doc = json.loads(t) if f.endswith(".json") else yaml.safe_load(t)
                except Exception:
                    doc = None
                for path, ops in ((doc or {}).get("paths") or (doc or {}).get("channels") or {}).items():
                    if isinstance(ops, dict):
                        for meth in ops:
                            if meth.lower() in ("get", "post", "put", "delete", "patch", "publish", "subscribe", "send", "receive"):
                                entries.append({"name": f"{meth.upper()} {path}", "style": style, "contract": f})
            if entries:
                existing = {i["name"] for i in c.get("interfaces", [])}
                c["interfaces"] = (c.get("interfaces", []) + [e for e in entries if e["name"] not in existing])[:20]
                c["evidence"] = sorted(set(c["evidence"]) | {f})[:12]

    def _owner_of_file(self, f):
        best, best_len = None, -1
        for cid, c in self.comps.items():
            d = c.get("_module")
            if d is None or c.get("parent"):
                continue
            if (d == "" or f.startswith(d + "/")) and len(d) > best_len:
                best, best_len = cid, len(d)
        return best

    def tests_and_ci(self):
        for c in self.comps.values():
            m = self.modules.get(c.get("_module"))
            if not m or c.get("parent"):
                continue
            tf = [f for f in self.r.under(m["dir"]) if re.search(r"(^|/)src/test/|_test\.go$|(^|/)test_[^/]+\.py$|_test\.py$|"
                                                                   r"\.(test|spec)\.[jt]sx?$|(^|/)__tests__/", f)]
            if tf:
                self.tests.append({"id": f"TEST-{len(self.tests) + 1:02d}", "type": "unit", "stage": "ci",
                                   "verifies": [], "description": f"{len(tf)} test files in {c['name']} (e.g. {tf[0]})"})
        wf = [f for f in self.r.files if re.search(r"^\.github/workflows/.+\.ya?ml$|(^|/)\.gitlab-ci\.yml$|(^|/)Jenkinsfile$|"
                                                 r"azure-pipelines\.ya?ml$|^\.circleci/config\.yml$", f)]
        jobs, tools = [], set()
        for f in wf:
            t = self.r.text(f)
            for doc in yaml_docs(t):
                for j in (doc.get("jobs") or {}):
                    jobs.append(f"{PurePosixPath(f).stem}:{j}")
            for tool in SECURITY_TOOLS:
                if re.search(tool, t, re.I):
                    tools.add(tool)
        if any(PurePosixPath(f).name in ("dependabot.yml", "dependabot.yaml", "renovate.json", ".renovaterc") for f in self.r.files):
            tools.add("dependency updates (Dependabot/Renovate)")
        if wf:
            self.sdlc = {"ci": ", ".join(wf[:6]), "pipeline": jobs[:20] or ["(jobs not parsed)"],
                         "security_tools": sorted(tools) or ["none found"]}
        missing = [t for t in ("SAST (codeql/semgrep)", "dependency scanning", "secret scanning", "container scanning")
                   if not ({"SAST (codeql/semgrep)": {"codeql", "semgrep", "sonar"}, "dependency scanning":
                            {"dependency-review", "snyk", "osv-scanner", "owasp", "dependency updates (Dependabot/Renovate)"},
                            "secret scanning": {"gitleaks", "trufflehog"}, "container scanning": {"trivy", "grype", "snyk"}}[t] & tools)]
        if wf and missing:
            self.verify.append(f"CI has no {', '.join(missing)} that this scan could see.")
        elif not wf:
            self.verify.append("No CI workflows found.")

    # ---------- assemble
    def run(self):
        self._pending_dep_flows = []
        self.find_modules()
        self.build_components()
        self.add_dependency_components()
        self.assign_zones()
        self.discover_flows()
        self.build_children()
        self.contracts()
        self.tests_and_ci()
        # flows that ended up referring to collapsed or removed things are fine; number them
        for i, f in enumerate(self.flows, 1):
            f["id"] = f"F-{i:03d}"
        # verification items
        for f in self.flows:
            if f["confidence"] == "low":
                self.verify.append(f"`{f['id']}` {f['from']} → {f['to']}: inferred ({f['description']}). Confirm it exists.")
        crossing_unknown = [f for f in self.flows if self._zone(f["from"]) != self._zone(f["to"])
                            and (f["auth"].startswith("unknown") or f["encryption"].startswith(("unknown", "none")))]
        for c in self.comps.values():
            if c["kind"] in ("agent", "llm", "mcp-server") and not c.get("parent"):
                self.verify.append(f"`{c['id']}` is agentic ({c['kind']}): add LLM/agent threats (prompt injection, "
                                   "excessive agency, data disclosure) and confirm tool permissions.")
        return crossing_unknown

    def _zone(self, nid):
        n = self.all_nodes().get(nid) or {}
        return n.get("zone")

    def model(self, source):
        comps = []
        for c in self.comps.values():
            out = {k: v for k, v in c.items() if not k.startswith("_") and v not in (None, "", [])}
            if c.get("_security"):
                out["security_notes"] = c["_security"]
            out.setdefault("responsibility", "unknown (verify)")
            comps.append(out)
        zones_used = {c["zone"] for c in self.comps.values()} | {a["zone"] for a in self.actors.values()}
        zone_defs = [{"id": "internet", "name": "Public internet", "trust": 0},
                     {"id": "external", "name": "Third-party services", "trust": 1},
                     {"id": "edge", "name": "Edge (UI / gateway)", "trust": 1},
                     {"id": "app", "name": "Application", "trust": 2},
                     {"id": "data", "name": "Data", "trust": 3}]
        model = {
            "meta": {"name": self.name, "version": f"@{source['ref'][:7]}" if source.get("ref") else "working copy", "mode": "as-is",
                     "level": "lld" if any(c.get("parent") for c in comps) and sum(1 for c in comps if not c.get("parent")) <= 40
                     else "hla", "status": "draft",
                     "owners": ["unassigned"], "date": datetime.date.today().isoformat(), "source": source,
                     "generated_by": "archway discover.py (verify before relying on it)"},
            "context": {"problem": f"As-is architecture of {self.name}, mapped from its repository.",
                        "goals": ["Show what exists today, with evidence for every element"],
                        "assumptions": ["Zones are inferred from component kinds, not from network configuration",
                                        "Flows come from configuration and code references; runtime-only connections may be missing"]},
            "quality_attributes": [],
            "actors": list(self.actors.values()),
            "zones": [z for z in zone_defs if z["id"] in zones_used],
            "components": comps,
            "flows": self.flows,
            "threats": [], "decisions": [], "tests": self.tests,
        }
        if self.deployment:
            model["deployment"] = self.deployment
        if self.sdlc:
            model["sdlc"] = self.sdlc
        return sanitize(model)


# ---------------------------------------------------------------- report
def report(d, model, crossing_unknown, gate, source, elapsed):
    comps = model["components"]
    tops = [c for c in comps if not c.get("parent")]
    kinds = Counter(c["kind"] for c in tops)
    conf = Counter(f["confidence"] for f in model["flows"])
    lines = [f"# Discovery report: {model['meta']['name']}", "",
             f"Source: {source.get('url') or source.get('path')}" + (f" @ `{source['ref'][:12]}`" if source.get("ref") else "")
             + (" (with uncommitted changes)" if source.get("dirty") else ""),
             f"Scanned {len(d.r.files)} files{' (limit reached; large repo truncated)' if d.r.truncated else ''} in {elapsed:.1f}s. "
             "Nothing in the repository was executed.", "",
             "## Summary", "",
             f"- **{len(tops)} components** ({', '.join(f'{n} {k}' for k, n in kinds.most_common())})"
             + (f", plus {len(comps) - len(tops)} LLD components inside them" if len(comps) > len(tops) else ""),
             f"- **{len(model['flows'])} flows**: {conf.get('high', 0)} high confidence (explicit config/code), "
             f"{conf.get('medium', 0)} medium, {conf.get('low', 0)} low (inferred)",
             f"- Gate check ({model['meta']['level'].upper()}): {len(gate.errors)} errors, {len(gate.warns)} warnings. "
             "In an as-is map these are the review checklist, not failures of the scan.", ""]
    lines += ["## Components", "", "| Id | Kind | Tech | Zone | Evidence |", "|---|---|---|---|---|"]
    for c in tops:
        lines.append(f"| {c['id']} | {c['kind']} | {c.get('tech', '')} | {c['zone']} | {', '.join(c.get('evidence', [])[:3])} |")
    lines += ["", "## Verify before relying on this map", ""]
    seen = set()
    for v in d.verify:
        if v not in seen:
            seen.add(v)
            lines.append(f"- [ ] {v}")
    if crossing_unknown:
        lines.append(f"- [ ] {len(crossing_unknown)} flows cross a trust boundary with unknown or missing auth/encryption: "
                     + ", ".join(f"`{f['id']}`" for f in crossing_unknown[:15]) + ". Dev configs often differ from production.")
    lines.append("- [ ] Zones (edge / app / data / external) are inferred from component kinds. Check them against the real network.")
    if d.notes.get("libraries"):
        lines += ["", "## Libraries (not deployable, not drawn)", "", *[f"- {x}" for x in d.notes["libraries"]]]
    if d.notes.get("lld"):
        lines += ["", "## Not shown at LLD level", "", *[f"- {x}" for x in d.notes["lld"]]]
    if model.get("sdlc"):
        s = model["sdlc"]
        lines += ["", "## CI / SDLC", "", f"- Workflows: {s['ci']}", f"- Security tooling seen: {', '.join(s['security_tools'])}"]
    lines += ["", "## Next steps", "",
              "1. Work through the checklist above; fix the model where the scan guessed wrong.",
              "2. Add threats for agentic components and boundary-crossing flows, then ADRs for decisions you can confirm.",
              "3. `validate_model.py model.yaml --repo <repo>` in CI keeps this map honest as the code changes."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- source handling
def resolve_source(arg, ref, workdir):
    p = Path(arg).expanduser()
    if p.exists():
        root = p.resolve()
        src = {"path": root.name}  # never the absolute local path: it ends up in published pages
        try:
            run = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True,  # noqa: E731
                                            timeout=10).stdout.strip()
            top = run("rev-parse", "--show-toplevel")
            url = run("config", "--get", "remote.origin.url")
            sha = run("rev-parse", "HEAD")
            if top and url:
                src["url"] = normalize_url(url)
                sub = os.path.relpath(root, Path(top).resolve()).replace("\\", "/")
                if sub != ".":
                    src["subdir"] = sub
            if sha:
                src["ref"] = sha
                if run("status", "--porcelain", "--untracked-files=no", "--", "."):
                    src["dirty"] = True  # the map shows uncommitted changes, not exactly this commit
        except (OSError, subprocess.SubprocessError):
            pass
        return root, src, None
    if re.fullmatch(r"[\w.-]+/[\w.-]+", arg):
        arg = f"https://github.com/{arg}"
    if not re.match(r"https://", arg):
        sys.exit(f"Not a local path or an https git URL: {arg}")
    dest = Path(workdir) / "repo"
    cmd = ["git", "-c", "core.symlinks=false", "-c", "protocol.file.allow=never", "clone", "--depth", "1",
           "--no-tags", "--single-branch"]
    if ref:
        cmd += ["--branch", ref]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    r = subprocess.run(cmd + [arg, str(dest)], capture_output=True, text=True, env=env, timeout=900)
    if r.returncode != 0:
        sys.exit(f"git clone failed: {r.stderr.strip()[-400:]}")
    sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return dest, {"url": normalize_url(arg), "ref": sha}, dest


def normalize_url(url):
    """Public form of a git remote: https, never with a user name, password or token in it."""
    url = re.sub(r"^git@([^:]+):", r"https://\1/", url.strip())
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    if not parts.scheme or not parts.hostname:
        return ""
    host = parts.hostname + (f":{parts.port}" if parts.port and parts.scheme.lower() not in ("ssh", "git") else "")
    scheme = "https" if parts.scheme.lower() in ("ssh", "git", "git+ssh", "http", "https") else parts.scheme.lower()
    return re.sub(r"\.git$", "", urllib.parse.urlunsplit((scheme, host, parts.path, "", "")))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="local path, https git URL, or GitHub owner/repo")
    ap.add_argument("--out", default="archway-map")
    ap.add_argument("--ref", help="branch or tag to clone (remote sources)")
    ap.add_argument("--name", help="system name (default: repository name)")
    ap.add_argument("--max-children", type=int, default=8, help="LLD components per container (default 8)")
    ap.add_argument("--render", action="store_true", help="also render the live map")
    ap.add_argument("--elk", help="inline a local elk.bundled.js when rendering (offline)")
    ap.add_argument("--mermaid", help="inline a local mermaid.min.js when rendering (offline)")
    ap.add_argument("--public", action="store_true", help="render a shareable map (see render.py --public)")
    ap.add_argument("--keep-clone", action="store_true", help="keep the temporary clone of a remote repo")
    args = ap.parse_args()

    import time
    t0 = time.time()
    work = tempfile.mkdtemp(prefix="archway-discover-")
    try:
        root, source, clone = resolve_source(args.source, args.ref, work)
        t0 = time.time()  # scan time only: clone time depends on the network, not on this tool
        name = args.name or (root.name if source.get("subdir") or not source.get("url")
                             else re.sub(r"\.git$", "", source["url"].rstrip("/").split("/")[-1]))
        repo = Repo(root)
        d = Discovery(repo, name, args.max_children)
        crossing_unknown = d.run()
        if repo.budget_hit:
            d.verify.append("The scan hit its read budget (512 MB); some large files were not read. Scan a subfolder for detail.")
        model = d.model(source)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from validate_model import validate
        gate = validate(model, model["meta"]["level"], str(root))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        header = ("# As-is architecture model generated by ArchWay discover.py.\n"
                  "# Every component and flow cites evidence. Verify the checklist in discovery-report.md,\n"
                  "# then edit this file freely: it is now the source of truth for the map.\n")
        (out / "model.yaml").write_text(header + yaml.safe_dump(model, sort_keys=False, allow_unicode=True, width=120),
                                        encoding="utf-8")
        (out / "discovery-report.md").write_text(report(d, model, crossing_unknown, gate, source, time.time() - t0),
                                                 encoding="utf-8")
        tops = [c for c in model["components"] if not c.get("parent")]
        print(f"Mapped {name}: {len(tops)} components ({len(model['components']) - len(tops)} LLD), "
              f"{len(model['flows'])} flows -> {out / 'model.yaml'}")
        print(f"Review checklist: {out / 'discovery-report.md'}")
        if args.render:
            cmd = [sys.executable, str(Path(__file__).resolve().parent / "render.py"), str(out / "model.yaml"), "--out", str(out)]
            if args.elk:
                cmd += ["--elk", args.elk]
            if args.mermaid:
                cmd += ["--mermaid", args.mermaid]
            if args.public:
                cmd += ["--public"]
            subprocess.run(cmd, check=True)
        if clone and args.keep_clone:
            kept = out / "repo"
            shutil.move(str(clone), str(kept))
            print(f"Clone kept at {kept}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
