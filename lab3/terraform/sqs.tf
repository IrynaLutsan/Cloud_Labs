#черга вимірювань: приймач лише складає сюди повідомлення
resource "aws_sqs_queue" "measurements" {
  name                       = "${var.project}-measurements"
  message_retention_seconds  = 86400 # 1 доба: для демонстрації достатньо
  visibility_timeout_seconds = 180   # шість тайм-аутів функції, як радить AWS
  receive_wait_time_seconds  = 20    # long polling: менше порожніх запитів
}
