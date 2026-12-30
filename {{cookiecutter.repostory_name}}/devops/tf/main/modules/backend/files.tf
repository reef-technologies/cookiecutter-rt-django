# Cloud-init writes two kinds of files on an instance. Secrets and small values, such as .env,
# are SSM parameters (parameters.*.tf). The configuration files are not secret, and they do not
# fit SSM: a Standard parameter holds 4 KB and may not contain double curly braces, and with the
# default answers docker-compose.yml, the nginx template and config.alloy are larger. They are
# objects in this bucket, and cloud-init saves each of them at the path given by its key.
resource "aws_s3_bucket" "files" {
  bucket_prefix = "${substr(local.name_env, 0, 30)}-files-"
  force_destroy = true

  tags = {
    Project = var.name
    Env     = var.env
  }
}

resource "aws_s3_bucket_public_access_block" "files" {
  bucket                  = aws_s3_bucket.files.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "compose" {
  bucket = aws_s3_bucket.files.id
  key    = "docker-compose.yml"
  content = templatefile("../../files/docker-compose.yml", {
    name         = var.name
    env          = var.env
    region       = var.region
    ecr_base_url = var.ecr_base_url
    ecr_image    = var.ecr_image
    vpc_cidr     = var.vpc_cidr
  })
}

resource "aws_s3_object" "nginx" {
  for_each = setunion(
    [for file in fileset("../../files/nginx/templates", "*") : "templates/${file}"],
    [for file in fileset("../../files/nginx/config_helpers", "*") : "config_helpers/${file}"],
  )
  bucket  = aws_s3_bucket.files.id
  key     = "nginx/${each.value}"
  content = file("../../files/nginx/${each.value}")
}

{% if cookiecutter.observability %}
resource "aws_s3_object" "alloy_config" {
  bucket  = aws_s3_bucket.files.id
  key     = "alloy/config.alloy"
  content = file("../../files/alloy/config.alloy")
}
{% endif %}

{% if cookiecutter.rt_security_collector %}
resource "aws_s3_object" "rt_security_collector" {
  bucket  = aws_s3_bucket.files.id
  key     = "rt-security-collector.sh"
  content = file("../../../../../bin/rt-security-collector.sh")
}
{% endif %}

# The instances may read this bucket and nothing else in S3.
resource "aws_iam_role_policy" "files" {
  name = "files"
  role = aws_iam_role.self.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.files.arn
      },
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.files.arn}/*"
      },
    ]
  })
}

# These files were SSM parameters before. Terraform forgets the parameters and leaves them in place: if an
# apply stops half way, the launch template still reads them. Later they do no harm, as cloud-init saves
# the objects of the bucket last.
removed {
  from = aws_ssm_parameter.compose
  lifecycle {
    destroy = false
  }
}

removed {
  from = aws_ssm_parameter.alloy_config
  lifecycle {
    destroy = false
  }
}

removed {
  from = aws_ssm_parameter.helpers
  lifecycle {
    destroy = false
  }
}

removed {
  from = aws_ssm_parameter.templates
  lifecycle {
    destroy = false
  }
}
