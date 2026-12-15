#HTTP-шлюз із прямою інтеграцією в SQS (без функції-приймача)
data "aws_caller_identity" "current" {}

resource "aws_api_gateway_rest_api" "main" {
  name = "${var.project}-api"

  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

#роль, з якою шлюз пише в чергу: дозволено лише SendMessage і лише в цю чергу
resource "aws_iam_role" "api_to_sqs" {
  name = "${var.project}-api-to-sqs"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "apigateway.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "api_to_sqs" {
  name = "send-measurements"
  role = aws_iam_role.api_to_sqs.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "sqs:SendMessage"
      Resource = aws_sqs_queue.measurements.arn
    }]
  })
}

resource "aws_api_gateway_resource" "measurements" {
  rest_api_id = aws_api_gateway_rest_api.main.id
  parent_id   = aws_api_gateway_rest_api.main.root_resource_id
  path_part   = "measurements"
}

resource "aws_api_gateway_model" "measurement" {
  rest_api_id  = aws_api_gateway_rest_api.main.id
  name         = "Measurement"
  content_type = "application/json"
  schema       = file("${path.module}/measurement.schema.json")
}

resource "aws_api_gateway_request_validator" "body" {
  rest_api_id           = aws_api_gateway_rest_api.main.id
  name                  = "validate-body"
  validate_request_body = true
}

resource "aws_api_gateway_method" "post" {
  rest_api_id          = aws_api_gateway_rest_api.main.id
  resource_id          = aws_api_gateway_resource.measurements.id
  http_method          = "POST"
  authorization        = "NONE"
  api_key_required     = true # перевірка заголовка x-api-key
  request_validator_id = aws_api_gateway_request_validator.body.id

  request_models = {
    "application/json" = aws_api_gateway_model.measurement.name
  }
}

resource "aws_api_gateway_integration" "sqs" {
  rest_api_id             = aws_api_gateway_rest_api.main.id
  resource_id             = aws_api_gateway_resource.measurements.id
  http_method             = aws_api_gateway_method.post.http_method
  type                    = "AWS"
  integration_http_method = "POST"
  uri                     = "arn:aws:apigateway:${var.region}:sqs:path/${data.aws_caller_identity.current.account_id}/${aws_sqs_queue.measurements.name}"
  credentials             = aws_iam_role.api_to_sqs.arn
  passthrough_behavior    = "NEVER" # інший Content-Type отримає 415

  request_parameters = {
    "integration.request.header.Content-Type" = "'application/x-www-form-urlencoded'"
    "integration.request.header.Accept"       = "'application/json'"
  }

  request_templates = {
    "application/json" = "Action=SendMessage&MessageBody=$util.urlEncode($input.body)"
  }
}

resource "aws_api_gateway_method_response" "status" {
  for_each = toset(["202", "500"])

  rest_api_id = aws_api_gateway_rest_api.main.id
  resource_id = aws_api_gateway_resource.measurements.id
  http_method = aws_api_gateway_method.post.http_method
  status_code = each.key
}

resource "aws_api_gateway_integration_response" "accepted" {
  rest_api_id       = aws_api_gateway_rest_api.main.id
  resource_id       = aws_api_gateway_resource.measurements.id
  http_method       = aws_api_gateway_method.post.http_method
  status_code       = aws_api_gateway_method_response.status["202"].status_code
  selection_pattern = "200"

  response_templates = {
    "application/json" = "{\"message_id\": \"$input.path('$.SendMessageResponse.SendMessageResult.MessageId')\"}"
  }

  depends_on = [aws_api_gateway_integration.sqs]
}

#будь-яка інша відповідь черги — помилка сервера
resource "aws_api_gateway_integration_response" "failed" {
  rest_api_id = aws_api_gateway_rest_api.main.id
  resource_id = aws_api_gateway_resource.measurements.id
  http_method = aws_api_gateway_method.post.http_method
  status_code = aws_api_gateway_method_response.status["500"].status_code

  response_templates = {
    "application/json" = "{\"error\": \"failed to enqueue message\"}"
  }

  depends_on = [aws_api_gateway_integration.sqs]
}

#опис помилки валідації у відповіді 400 (текстом: опис містить лапки, які зламали б JSON)
resource "aws_api_gateway_gateway_response" "bad_body" {
  rest_api_id   = aws_api_gateway_rest_api.main.id
  response_type = "BAD_REQUEST_BODY"
  status_code   = "400"

  response_parameters = {
    "gatewayresponse.header.Content-Type" = "'text/plain; charset=utf-8'"
  }

  response_templates = {
    "application/json" = "Invalid request body: $context.error.validationErrorString"
  }
}

resource "aws_api_gateway_deployment" "main" {
  rest_api_id = aws_api_gateway_rest_api.main.id

  #нове розгортання після будь-якої зміни API
  triggers = {
    redeploy = sha1(join(",", [
      filesha1("${path.module}/api.tf"),
      filesha1("${path.module}/history.tf"),
      filesha1("${path.module}/blob.tf"),
      filesha1("${path.module}/measurement.schema.json"),
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [
    aws_api_gateway_integration.sqs,
    aws_api_gateway_integration_response.accepted,
    aws_api_gateway_integration_response.failed,
    aws_api_gateway_gateway_response.bad_body,
    aws_api_gateway_integration.history,
    aws_api_gateway_integration.uploads,
  ]
}

resource "aws_api_gateway_stage" "prod" {
  rest_api_id   = aws_api_gateway_rest_api.main.id
  deployment_id = aws_api_gateway_deployment.main.id
  stage_name    = "prod"
}

#ключ доступу і план використання з обмеженнями, щоб не вийти за ліміти
resource "aws_api_gateway_api_key" "emulator" {
  name = "${var.project}-emulator"
}

resource "aws_api_gateway_usage_plan" "emulator" {
  name = "${var.project}-usage-plan"

  api_stages {
    api_id = aws_api_gateway_rest_api.main.id
    stage  = aws_api_gateway_stage.prod.stage_name
  }

  throttle_settings {
    rate_limit  = 200 # три датчики по 20 мс дають 150 запитів/с
    burst_limit = 100
  }

  quota_settings {
    limit  = 200000
    period = "DAY"
  }
}

resource "aws_api_gateway_usage_plan_key" "emulator" {
  key_id        = aws_api_gateway_api_key.emulator.id
  key_type      = "API_KEY"
  usage_plan_id = aws_api_gateway_usage_plan.emulator.id
}
