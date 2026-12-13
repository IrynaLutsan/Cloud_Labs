variable "region" {
  description = "Регіон AWS"
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Префікс назв ресурсів"
  type        = string
  default     = "cloud-labs3"
}
