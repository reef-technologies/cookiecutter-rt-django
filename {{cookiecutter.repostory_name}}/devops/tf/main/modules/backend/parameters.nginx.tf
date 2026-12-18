locals {
  cert_dir   = "../../files/nginx/monitoring_certs"
  cert_files = fileset(local.cert_dir, "*.txt")

  certs = length(local.cert_files) > 0 ? [for cert_file in local.cert_files : {
    name: replace(cert_file, ".txt", "")
    content: "${local.cert_dir}/${cert_file}"
  }] : []
}

# The monitoring certificates include a private key, so they are SSM parameters. The nginx
# templates and config helpers are objects in the files bucket, see files.tf.
resource "aws_ssm_parameter" "certs" {
  count   = length(local.certs)
  name    = "/application/${var.name}/${var.env}/nginx/monitoring_certs/${local.certs[count.index].name}"
  type    = "SecureString"
  value   = file(local.certs[count.index].content)
}
