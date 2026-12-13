#черга вимірювань: приймач лише складає сюди повідомлення
resource "aws_sqs_queue" "measurements" {
  name                       = "${var.project}-measurements"
  message_retention_seconds  = 86400 # 1 доба: для демонстрації достатньо
  visibility_timeout_seconds = 60    # час на обробку функцією (завдання 3)
  receive_wait_time_seconds  = 20    # long polling: менше порожніх запитів
}
