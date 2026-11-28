# Example: keyword map for a fictional blog

Everything here is made up (`devnotes.example`). It shows the report shape. Generated with:

```
python3 scripts/keyword_map.py examples/fixture/rows.csv --page-totals examples/fixture/pages.csv --pages examples/fixture/pages.jsonl --min-impr 20 --top 10
```

## Keyword map: 7 pages with impressions, 10 queries

## Owners (page: primary query; top queries as impressions@position)
- /blog/autovacuum-is-not-optional (2470 impr, 53 clicks): **postgres autovacuum tuning**. postgres autovacuum tuning 1830@6.1; autovacuum settings 640@7.4
- /blog/max-connections-is-not-a-capacity-plan (1330 impr, 4 clicks): **postgres max_connections**. postgres max_connections 910@11.2; max connections postgres 420@12.8
- /blog/kubernetes-requests-are-a-bill (770 impr, 9 clicks): **kubernetes resource requests**. kubernetes resource requests 770@9.6
- /blog/six-weeks-of-vpa-recommendations (770 impr, 7 clicks): **kubernetes resource requests**. kubernetes resource requests 510@14.3; vpa recommendations 260@8.8
- /blog/node-pool-right-sizing-without-a-new-tool (480 impr, 7 clicks): **node pool right sizing**. node pool right sizing 300@5.2; gke node pool cost 180@15.9
- /blog/partition-the-events-table-early (95 impr, 0 clicks): **partition events table**. partition events table 95@18.4
- /blog/idle-namespace-tax (40 impr, 0 clicks): **idle namespaces cost**. idle namespaces cost 40@9.1

## Cannibalization (2+ pages share a query)
- "kubernetes resource requests" (1280): /blog/kubernetes-requests-are-a-bill 770@9.6, /blog/six-weeks-of-vpa-recommendations 510@14.3

## Striking distance (position 8-20)
- "postgres max_connections" -> /blog/max-connections-is-not-a-capacity-plan: 910 impr @ 11.2
- "kubernetes resource requests" -> /blog/kubernetes-requests-are-a-bill: 770 impr @ 9.6
- "kubernetes resource requests" -> /blog/six-weeks-of-vpa-recommendations: 510 impr @ 14.3
- "max connections postgres" -> /blog/max-connections-is-not-a-capacity-plan: 420 impr @ 12.8
- "vpa recommendations" -> /blog/six-weeks-of-vpa-recommendations: 260 impr @ 8.8
- "gke node pool cost" -> /blog/node-pool-right-sizing-without-a-new-tool: 180 impr @ 15.9
- "partition events table" -> /blog/partition-the-events-table-early: 95 impr @ 18.4
- "idle namespaces cost" -> /blog/idle-namespace-tax: 40 impr @ 9.1

## Retitle candidates (title shares no word with the primary query)
- /blog/max-connections-is-not-a-capacity-plan: "Your Connection Limit Is Not a Capacity Plan" vs "postgres max_connections" (1330)
- /blog/six-weeks-of-vpa-recommendations: "Six Weeks of VPA Recommendations" vs "kubernetes resource requests" (770)

## No search presence (1 live pages; basis: page totals)
- /blog/connection-pooling-on-a-budget
