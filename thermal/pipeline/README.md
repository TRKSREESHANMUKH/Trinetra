# From a thermal detection to a dashboard event

Trinetra is a team prototype. My work focused on the ETL and multi-source data fusion pipeline, with contributions to PostGIS facility association and the overall architecture. The example below follows that work from raw observations to the data the dashboard displays.

## Follow the data through the code

| Stage | Where to look | What happens |
| --- | --- | --- |
| Collect observations | [FIRMS history ingest](ingest/firms/30day_anomaly_history_ingest.py) and [facility imports](ingest/) | Download and retain FIRMS observations in dated windows. Separate feeds populate the industrial facility inventory. |
| Standardize and validate | [FIRMS preprocessing](transform/firms/30day_anomaly_preprocess.py) and [validation scripts](validate/) | Parse acquisition timestamps, check coordinates, and deduplicate observations. Prepare a daily baseline and a recent observation window for anomaly analysis. |
| Add facility context | [PostGIS facility matching](match/01_match_anomalies_to_industries.py) | Use `ST_DWithin` to find facilities within 375 m of an anomaly. Rank candidates by distance, breaking ties by facility ID. Keep the nearest distance and the number of matches as evidence. |
| Combine the evidence | [Fusion](../ml/fusion/01_build_fused_thermal_results.py), [land-cover enrichment](../ml/fusion/02_enrich_fused_results_with_landcover.py), and [classification rules](../ml/fusion/03_apply_source_classification_rules.py) | Join the baseline-based anomaly results, model classification, and industrial matching results. Add ESA WorldCover context and apply the rules that assign an application-facing classification. |
| Serve the result | [Fused CSV](../data/output/firms/fusion/fused_thermal_results_final.csv) and [API repository](../api/repository.py) | FastAPI reads the exported snapshot and supplies the map, alerts, and dashboard. The [refresh runner](refresh.py) orchestrates generation of that snapshot. |

## Walk through one event

Search the fused CSV for coordinate ID `15.186_76.659`. The snapshot records **two candidate facilities**, with the nearest at **347.9 m**. ESA WorldCover labels the area **Built-up**. The final rule assigns `industrial_event` because the current anomalous activity falls within 375 m of a known facility. The distance supports a suspected association. Establishing the actual source would require additional evidence.

The repository also contains separate [anomaly detection](../ml/anomaly/infer/) and [source classification](../ml/classification/infer/01_run_firms_classification.py) stages. Anomaly detection asks whether the observation is unusual for that location. The classifier uses XGBoost, LightGBM, and Random Forest to estimate the kind of source. Fusion brings both results together with spatial context.

## Explain my part in an interview

> I developed the ETL and data fusion pipeline and contributed to the PostGIS facility matching. A satellite hotspot tells us where heat was observed. To make it useful, we standardized the observations, compared them with a historical baseline, and joined anomalies to nearby facilities and land-cover data. The pipeline exports the evidence and the resulting classification so the dashboard can show why an event was flagged.

A good follow-up is the **375 m matching radius**. It is a prototype setting. A wider radius captures more candidates and can make attribution more ambiguous, especially where facilities cluster. To tune it, compare candidate distances and match counts against events with known sources.

This walkthrough follows the checked-in FIRMS and ESA WorldCover implementation. The broader project description includes INSAT-3D/3DR. The dashboard demo uses the bundled snapshot, and this walkthrough does not demonstrate an INSAT ingestion run.
