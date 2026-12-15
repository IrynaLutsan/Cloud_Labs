#сирі вимірювання у первинному вигляді (бонус)
resource "aws_dynamodb_table" "raw" {
  name         = "${var.project}-measurements-raw"
  billing_mode = "PAY_PER_REQUEST" # без резервування потужності: платимо за кожен запис
  hash_key     = "sensor_id"       # ключ розділу
  range_key    = "measured_at"     # ключ сортування

  attribute {
    name = "sensor_id"
    type = "S"
  }

  attribute {
    name = "measured_at"
    type = "S"
  }
}

#функції в приватних підмережах без NAT звертаються до DynamoDB через безкоштовну gateway-точку
resource "aws_vpc_endpoint" "dynamodb" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.dynamodb"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_vpc.main.main_route_table_id] # підмережі без власної таблиці маршрутів
}

#групі безпеки функцій потрібно дозволити вихідний трафік до цієї точки
resource "aws_vpc_security_group_egress_rule" "lambda_to_dynamodb" {
  security_group_id = aws_security_group.lambda.id
  prefix_list_id    = aws_vpc_endpoint.dynamodb.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_iam_role_policy" "processor_raw" {
  name = "write-raw-measurements"
  role = aws_iam_role.processor.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["dynamodb:PutItem", "dynamodb:BatchWriteItem"]
      Resource = aws_dynamodb_table.raw.arn
    }]
  })
}

resource "aws_iam_role_policy" "history_raw" {
  name = "read-raw-measurements"
  role = aws_iam_role.history.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "dynamodb:Query"
      Resource = aws_dynamodb_table.raw.arn
    }]
  })
}
