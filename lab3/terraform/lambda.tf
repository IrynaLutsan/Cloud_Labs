#функція обробки: запускається новими повідомленнями в черзі
data "archive_file" "processor" {
  type        = "zip"
  source_dir  = "${path.module}/../functions/build/processor" # спершу functions/build.sh
  output_path = "${path.module}/../functions/build/processor.zip"
}

resource "aws_iam_role" "processor" {
  name = "${var.project}-processor"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

#журнали, мережеві інтерфейси у VPC та читання з черги
resource "aws_iam_role_policy_attachment" "processor" {
  for_each = toset([
    "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole",
    "arn:aws:iam::aws:policy/service-role/AWSLambdaSQSQueueExecutionRole",
  ])

  role       = aws_iam_role.processor.name
  policy_arn = each.value
}

resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/${var.project}-processor"
  retention_in_days = 7
}

resource "aws_lambda_function" "processor" {
  function_name    = "${var.project}-processor"
  role             = aws_iam_role.processor.arn
  runtime          = "python3.13"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.processor.output_path
  source_code_hash = data.archive_file.processor.output_base64sha256
  memory_size      = 256
  timeout          = 30

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  environment {
    variables = {
      DB_HOST     = aws_db_instance.main.address
      DB_NAME     = aws_db_instance.main.db_name
      DB_USER     = aws_db_instance.main.username
      DB_PASSWORD = random_password.db.result
      DB_SSL_CA   = "/var/task/rds-ca.pem"
      RAW_TABLE   = aws_dynamodb_table.raw.name
      BUCKET      = aws_s3_bucket.images.bucket
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.processor,
    aws_cloudwatch_log_group.processor,
  ]
}

resource "aws_lambda_event_source_mapping" "processor" {
  event_source_arn                   = aws_sqs_queue.measurements.arn
  function_name                      = aws_lambda_function.processor.arn
  batch_size                         = 100
  maximum_batching_window_in_seconds = 5
  function_response_types            = ["ReportBatchItemFailures"]

  #не більше двох екземплярів одночасно, щоб не вичерпати з'єднання бази
  scaling_config {
    maximum_concurrency = 2
  }
}
