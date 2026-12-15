#черга недоставлених повідомлень (DLQ): сюди потрапляють повідомлення, які не вдалося обробити
resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project}-measurements-dlq"
  message_retention_seconds = 1209600 # 14 діб (максимум): час, щоб розібрати причину
}

#черга вимірювань: приймач лише складає сюди повідомлення
resource "aws_sqs_queue" "measurements" {
  name                       = "${var.project}-measurements"
  message_retention_seconds  = 86400 # 1 доба: для демонстрації достатньо
  visibility_timeout_seconds = 180   # шість тайм-аутів функції, як радить AWS
  receive_wait_time_seconds  = 20    # long polling: менше порожніх запитів

  #після трьох невдалих спроб повідомлення переміщується в DLQ
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}

#у DLQ можуть потрапляти повідомлення лише з основної черги
resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.measurements.arn]
  })
}
