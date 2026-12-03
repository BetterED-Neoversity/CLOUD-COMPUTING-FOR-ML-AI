# The bucket data is the imported Topic 1 bucket (generated.tf): configuration can be
# generated only for resources of the root module. models and logs are new.
#
# Prefixes of data (one bucket, zones as prefixes):
#   raw/  validated/ (manifests in validated/manifests/)  quarantine/  curated/
#   features/  training-sets/  reports/  docs/  predictions/

module "models" {
  source        = "./modules/bucket"
  name          = local.models_bucket
  component     = "models"
  versioning    = true
  force_destroy = var.force_destroy
  lifecycle_rules = [
    { id = "expire-old-versions-and-broken-uploads", prefix = "", noncurrent_days = 30 },
  ]
}

module "logs" {
  source        = "./modules/bucket"
  name          = local.logs_bucket
  component     = "observability"
  versioning    = false
  force_destroy = var.force_destroy
  lifecycle_rules = [
    { id = "expire-cloudtrail-after-90-days", prefix = "cloudtrail/", expiration_days = 90 },
    { id = "abort-broken-uploads", prefix = "" },
  ]
}
