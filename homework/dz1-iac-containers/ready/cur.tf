# CUR 2.0 through Data Exports: Parquet into logs/cur/, refreshed every time the
# billing data is refreshed (at least once a day), with resource IDs and tags.
# Data Exports lives in us-east-1 whatever the region of the bucket. One export of the
# account is enough: in the course account the platform owns it (manage_account_level = false).

resource "aws_bcmdataexports_export" "cur2" {
  count = local.account_level

  export {
    name        = "${local.p}-cur2"
    description = "CUR 2.0 of the course account for Athena in Topic 10"

    data_query {
      query_statement = <<-SQL
        SELECT identity_line_item_id, identity_time_interval, bill_billing_period_start_date,
               line_item_usage_account_id, line_item_line_item_type, line_item_usage_start_date,
               line_item_usage_end_date, line_item_product_code, line_item_usage_type,
               line_item_operation, line_item_resource_id, line_item_usage_amount,
               line_item_unblended_cost, line_item_net_unblended_cost, line_item_currency_code,
               product_region_code, pricing_unit, resource_tags
        FROM COST_AND_USAGE_REPORT
      SQL
      table_configurations = {
        COST_AND_USAGE_REPORT = {
          # AWS adds the billing view after creation; without it here the provider reports an inconsistent result
          BILLING_VIEW_ARN                      = "arn:aws:billing::${local.account_id}:billingview/primary"
          TIME_GRANULARITY                      = "DAILY"
          INCLUDE_RESOURCES                     = "TRUE"
          INCLUDE_MANUAL_DISCOUNT_COMPATIBILITY = "FALSE"
          INCLUDE_SPLIT_COST_ALLOCATION_DATA    = "FALSE"
        }
      }
    }

    destination_configurations {
      s3_destination {
        s3_bucket = module.logs.id
        s3_prefix = "cur"
        s3_region = var.region
        s3_output_configurations {
          overwrite   = "OVERWRITE_REPORT"
          format      = "PARQUET"
          compression = "PARQUET"
          output_type = "CUSTOM"
        }
      }
    }

    refresh_cadence {
      frequency = "SYNCHRONOUS"
    }
  }

  tags = {
    component = "observability"
  }

  depends_on = [aws_s3_bucket_policy.logs]
}
