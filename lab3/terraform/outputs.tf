output "ingest_url" {
  description = "Адреса приймача (TARGET_URL емулятора)"
  value       = "${aws_api_gateway_stage.prod.invoke_url}/${aws_api_gateway_resource.measurements.path_part}"
}

output "api_key" {
  description = "Ключ доступу (terraform output -raw api_key)"
  value       = aws_api_gateway_api_key.emulator.value
  sensitive   = true
}

output "history_url" {
  description = "Адреса історії вимірювань (замініть {sensor_id})"
  value       = "${aws_api_gateway_stage.prod.invoke_url}/sensors/{sensor_id}/history"
}

output "raw_table" {
  description = "Таблиця DynamoDB із сирими вимірюваннями"
  value       = aws_dynamodb_table.raw.name
}

output "upload_url" {
  description = "Адреса отримання посилання для завантаження знімка"
  value       = "${aws_api_gateway_stage.prod.invoke_url}/uploads"
}

output "images_bucket" {
  description = "Бакет зі знімками камер"
  value       = aws_s3_bucket.images.bucket
}

output "queue_url" {
  description = "URL черги вимірювань"
  value       = aws_sqs_queue.measurements.url
}

output "dlq_url" {
  description = "URL черги недоставлених повідомлень"
  value       = aws_sqs_queue.dlq.url
}
