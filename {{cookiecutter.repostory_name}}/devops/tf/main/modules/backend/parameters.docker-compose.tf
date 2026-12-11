data "aws_partition" "self" {}

# A Standard SSM parameter holds 4 KB, and with the default answers this file and config.alloy
# are larger. They are stored gzip-compressed and base64-encoded under a name ending in .gz.b64,
# which cloud-init decodes. Intelligent-Tiering moves a parameter to the Advanced tier (8 KB)
# only if it still does not fit.
resource "aws_ssm_parameter" "compose" {
  name = "/application/${var.name}/${var.env}/docker-compose.yml.gz.b64"
  type = "SecureString"
  tier = "Intelligent-Tiering"
  value = base64gzip(templatefile("../../files/docker-compose.yml", {
    name         = var.name
    env          = var.env
    region       = var.region
    ecr_base_url = var.ecr_base_url
    ecr_image    = var.ecr_image
    vpc_cidr     = var.vpc_cidr
  }))
}

{% if cookiecutter.observability %}
resource "aws_ssm_parameter" "alloy_config" {
  name  = "/application/${var.name}/${var.env}/alloy/config.alloy.gz.b64"
  type  = "SecureString"
  tier  = "Intelligent-Tiering"
  value = base64gzip(file("../../files/alloy/config.alloy"))
}
{% endif %}
