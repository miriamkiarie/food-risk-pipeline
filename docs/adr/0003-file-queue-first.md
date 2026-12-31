# Start the stream on a file queue, keep Redpanda as an upgrade

Status: accepted (2026-12-16)

Learning value is in offsets, at-least-once delivery and idempotent consumers, which FileQueue shows with no infrastructure. FileQueue has publish, poll and commit, the same three ideas as Kafka. Rejected for now: Kafka (heavy for one laptop), Redis Streams (fine, adds a service). Consequence: no parallel consumers; do not claim Kafka experience until the Redpanda adapter is built and run.
