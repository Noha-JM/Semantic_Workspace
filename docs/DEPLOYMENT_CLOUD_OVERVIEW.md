# Deployment and Cloud Overview

## System at a glance

Semantic Research Workspace is a containerized research application. The React/Vite frontend is served by Nginx; a FastAPI API handles search, GraphRAG and metadata; Redis/RQ separates long-running paper ingestion from API requests. Workers fetch PDFs, store them in MinIO, process text and embeddings, and update PostgreSQL/pgvector and Neo4j. PostgreSQL holds the primary relational/vector data; Neo4j provides graph retrieval. The LLM and scholarly metadata APIs are external dependencies when configured.

```text
Users → Nginx / Ingress → Frontend and FastAPI
                              ├─ PostgreSQL + pgvector
                              ├─ Neo4j
                              ├─ Redis → RQ ingestion workers
                              └─ MinIO (PDF objects)
```

## Deployment options

| Option | Use | What is configured |
|---|---|---|
| Docker Compose | Local development or a single-host deployment | App, worker, PostgreSQL, Redis, MinIO and Neo4j; production override adds Nginx/TLS, restart policies and memory limits. Named volumes retain state. |
| Kubernetes | Cluster deployment and horizontal scaling | Deployments for API/frontend/workers; StatefulSets and PVCs for data services; health probes, rolling updates, resource requests, Services and optional Ingress. |
| Azure AKS overlay | Small cloud demo / student subscription | Dedicated autoscaling worker pool (0–2 nodes), KEDA queue scaling (0–4 worker pods), frontend LoadBalancer and image registry integration. The documented setup is constrained by Azure for Students quota and credit. |

Secrets are supplied outside manifests (Compose `.env` or Kubernetes Secrets); images need to be available to the target host/cluster registry. See [Kubernetes deployment](../infrastructure/k8s/README.md), [Azure AKS plan](../infrastructure/azure/README.md), and [cloud architecture notes](CLOUD_ARCHITECTURE.md).

## Cloud platform building blocks

The cloud deployment described in this repository uses **Microsoft Azure**. The app containers themselves are largely portable to other cloud providers, but the documented cluster creation, registry, worker node pool, public entry point and backup destination use Azure-specific services.

| Cloud concern | Current Azure design | Role |
|---|---|---|
| Compute and orchestration | Azure Kubernetes Service (AKS), Free control-plane tier | Runs Kubernetes workloads and manages deployments, services, probes and scaling. The control-plane tier does not remove the cost of worker VMs or other resources. |
| Virtual machines | One `Standard_D2s_v3` system node; a `Standard_D2_v3` worker pool from zero to two nodes | The system node hosts the app and single-copy data services; isolated worker nodes handle queued ingestion. |
| Container images | Azure Container Registry (ACR), Basic SKU in the sample | Stores backend/frontend images and a mirrored MinIO image. AKS managed identity is attached for registry pulls. Use versioned image tags for repeatable releases. |
| Public traffic | Azure Load Balancer in the AKS overlay; optional Kubernetes Ingress in the generic manifests | Publishes the frontend. Nginx serves the frontend and proxies API calls. Configure DNS and TLS certificates before public use. |
| Persistent storage | Kubernetes PVCs using the cluster's default StorageClass | Persists PostgreSQL, Redis, MinIO and Neo4j data across pod restarts. Actual disk class, size, performance and cost depend on the chosen StorageClass and cloud region. |
| Backup/object storage | Azure Blob Storage (planned backup target); MinIO currently stores application PDFs | The daily job is configured to export PostgreSQL and MinIO data to Blob, retaining seven days, but is suspended until the storage account and Secret are provisioned. |
| Identity and secrets | AKS managed identity for ACR pulls; Kubernetes Secrets for app/database credentials | Avoids embedding registry access in manifests. For a longer-lived deployment, integrate a managed secret store such as Azure Key Vault and rotate credentials. |
| Autoscaling | Kubernetes HPA, KEDA, and AKS cluster autoscaler | HPA reacts to CPU for API/frontend; KEDA reacts to Redis queue depth for workers; AKS adds/removes worker VMs when pods cannot fit. These are separate layers of scaling. |

### Network and request path

The public entry point is the Azure Load Balancer in the AKS overlay. It forwards traffic to the frontend Service; frontend Nginx serves static assets and routes same-origin API requests to the backend Service. The backend and worker communicate with PostgreSQL, Redis, MinIO and Neo4j through cluster-internal Services. Keep databases and Redis private to the cluster; only publish the frontend/API edge. The generic Ingress manifest uses a placeholder hostname and assumes an Ingress controller is installed. Configure DNS, allowed CORS origins and TLS at the edge for a real hostname.

The standalone Compose production path instead exposes ports 80/443 through an Nginx reverse proxy and expects TLS files to be mounted. Its Nginx documentation recommends Azure Key Vault-managed certificates or Let's Encrypt; certificates and private keys must stay out of source control.

### Cloud deployment lifecycle

1. Build backend and frontend images for the target node architecture, then push them to ACR (or another registry accessible by the cluster).
2. Create AKS and its system pool, attach ACR with managed identity, and add the tainted worker pool with cluster autoscaling enabled.
3. Install KEDA and Metrics Server, create the namespace and Kubernetes Secrets, then apply configuration and stateful services.
4. Wait for PostgreSQL, run the schema migration Job, deploy app workloads and autoscalers, then configure the public endpoint, DNS and TLS.
5. For releases, publish tagged images, run the migration Job when schemas change, and roll out the app. Check rollout status, pod scheduling, HPA/KEDA state and cluster events.

This is an infrastructure recipe, not a fully automated Infrastructure-as-Code project: the Azure guide uses `az` CLI commands and Kubernetes manifests. Review the rendered AKS Kustomize overlay and resource substitutions before applying it. The AKS database begins empty; local Compose or kind data is not migrated automatically.

### Cost and environment fit

The sample is a short-lived student/demo environment. The Azure guide estimates the system VM alone at about USD 76.65 per 730-hour month using its listed regional price; disks, load balancing, registry, networking and active worker nodes add cost. Prices, quotas and offers vary, so treat that figure as an estimate from the deployment notes rather than a current quote. Stop the cluster when idle or remove its resource group when finished; retained disks and other resources can still incur charges. A Free AKS control plane does not mean a free cluster.

For production, size the VM pools and storage from measured demand, choose an appropriate AKS support tier and availability-zone strategy, budget for network egress and managed services, and set cloud budgets/alerts. Keep workers on a separate pool if PDF processing should scale independently from interactive API traffic.

## Scaling and speed

- **Web/API:** Kubernetes starts with two backend replicas and an HPA configured for 2–8 replicas at 70% CPU. The AKS overlay narrows that to 2–3. The frontend HPA is 2–6 generally, and fixed at two in the AKS overlay. Compose runs two Uvicorn workers in one backend container; it is a vertical/single-host setup.
- **Ingestion:** Redis/RQ makes PDF work asynchronous, so uploads/search requests need not wait for extraction and embedding. KEDA scales workers from queue depth (generic cluster: 1–8; AKS: 0–4). AKS can add up to two worker nodes, so both pod and node capacity are bounded.
- **Data services:** PostgreSQL, Redis, MinIO and Neo4j are single replicas with persistent volumes. They are the main scale and availability ceiling: extra API/worker pods still depend on the capacity and uptime of these services. PVC persistence is not replication or high availability.
- **Performance expectation:** Web/API capacity can grow by adding replicas, while ingestion throughput grows with worker count, subject to CPU, memory, database, object-store and external API limits. There are no repository-provided end-to-end throughput or latency benchmarks, so a numeric requests-per-second or papers-per-hour claim would be speculative. The vector IVFFlat index is described as demo-scale and may need retuning for a larger corpus.
- **Cloud scale ceiling:** The documented AKS student setup is intended for demos, not continuous production. It has one small system node, up to two worker nodes, and single-instance databases. The configured replica maxima are not guaranteed capacity: available nodes, CPU/memory, quotas and storage determine whether pods can actually schedule.

## Reliability and operational notes

Kubernetes uses readiness/liveness checks and rolling updates for stateless app pods. Persistent volumes preserve state through pod restarts, but a failure of the sole stateful pod or its node can interrupt service. The daily PostgreSQL/MinIO backup job to Azure Blob is present but suspended until storage and credentials are configured. The documented recovery target is roughly a 24-hour RPO and about one-hour RTO; Neo4j is rebuilt from PostgreSQL and queued work may need re-enqueueing.

For production growth, first measure API latency, ingestion queue wait/time, worker throughput, database saturation and storage I/O. Then scale the bottleneck: add workers/nodes for ingestion, move PostgreSQL and Redis to managed services, use durable cloud object storage for PDFs, and configure database replication/backups and monitoring. Validate capacity with representative load tests before promising a service level.

The recommended production evolution is to move PostgreSQL to Azure Database for PostgreSQL, Redis to Azure Cache for Redis (or its supported successor), and PDFs/backups to Azure Blob Storage or another managed S3-compatible object store. Keep Neo4j only if graph workloads justify its operational cost; it is treated as a rebuildable derived index in the recovery procedure. These are migration recommendations, not services already provisioned by the manifests.

## Useful operational signals

The API exposes `/health`, `/health/ready` and `/metrics`; metrics are in-process and reset on restart unless scraped. Kubernetes operators can watch `kubectl get hpa,scaledobject,pods -n srw -w` to see pod scaling. For AKS node scaling, inspect the worker node pool and pending pods. Cloud deployment steps and backup setup are in the linked infrastructure guides above.
