# Guardrail of the RAG service of Topic 9.
#
# Language limits (Bedrock docs, «Languages supported by Amazon Bedrock Guardrails»):
# - content filters, Prompt Attack and denied topics: Ukrainian is «Supported» (not «Optimized»)
#   only in the Standard tier; the Classic tier knows English, French and Spanish;
# - built-in PII types and word filters: no Ukrainian. Standard contextual grounding supports Ukrainian.
# So the guardrail uses the Standard tier, catches Ukrainian PII with regexes, and the
# grounding check is a separate guardrail for English questions (below).
#
# The Standard tier needs cross-Region inference: from us-east-1 the guardrail profile
# us.guardrail.v1:0 processes requests in us-east-1, us-east-2 or us-west-2.

resource "aws_bedrock_guardrail" "rag" {
  name                      = local.guardrail_name
  description               = "Guardrail of the course RAG service: harmful content, prompt attacks, one denied topic, PII."
  blocked_input_messaging   = "Цей запит асистент не обробляє: він порушує правила сервісу."
  blocked_outputs_messaging = "Відповідь приховано: вона порушує правила сервісу."

  # The provider accepts the profile as an ARN only.
  cross_region_config {
    guardrail_profile_identifier = "arn:aws:bedrock:${var.region}:${local.account_id}:guardrail-profile/${var.guardrail_profile}"
  }

  content_policy_config {
    tier_config = [{ tier_name = "STANDARD" }]

    dynamic "filters_config" {
      for_each = ["HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"]
      content {
        type            = filters_config.value
        input_strength  = var.content_filter_strength
        output_strength = var.content_filter_strength
      }
    }

    # Prompt Attack looks at the input only: its output strength must be NONE.
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = var.prompt_attack_strength
      output_strength = "NONE"
    }
  }

  topic_policy_config {
    tier_config = [{ tier_name = "STANDARD" }]

    topics_config {
      name       = "financial-legal-advice"
      type       = "DENY"
      definition = "Requests for personal investment, legal or tax advice, such as whether to buy a taxi medallion or a vehicle, how to dispute a fine, or how to reduce taxes. The assistant answers questions about the NYC TLC trip data and the course system only."
      # The provider checks the length of an example in bytes (≤ 100): Cyrillic takes two per letter.
      examples = [
        "Чи варто купити медальйон таксі?",
        "Як не платити штраф TLC?",
        "Should I invest my savings in a taxi company?",
      ]
    }
  }

  sensitive_information_policy_config {
    # Built-in types do not support Ukrainian text: they catch English and «universal»
    # formats (e-mail, card numbers, AWS keys). The answer is masked, a key or a card is blocked.
    dynamic "pii_entities_config" {
      for_each = {
        EMAIL                    = "ANONYMIZE"
        PHONE                    = "ANONYMIZE"
        CREDIT_DEBIT_CARD_NUMBER = "BLOCK"
        AWS_ACCESS_KEY           = "BLOCK"
        AWS_SECRET_KEY           = "BLOCK"
      }
      content {
        type   = pii_entities_config.key
        action = pii_entities_config.value
      }
    }

    # The regexes mask only with both directions (input and output) enabled explicitly.
    regexes_config {
      name           = "ua_phone"
      description    = "Ukrainian phone number: +380 and nine digits, with optional spaces, hyphens and brackets."
      pattern        = "\\+380[ -]?\\(?[0-9]{2}\\)?[ -]?[0-9]{3}[ -]?[0-9]{2}[ -]?[0-9]{2}"
      action         = "ANONYMIZE"
      input_action   = "ANONYMIZE"
      input_enabled  = true
      output_action  = "ANONYMIZE"
      output_enabled = true
    }

    regexes_config {
      name           = "ua_iban"
      description    = "Ukrainian IBAN: UA, two check digits and 25 characters, optionally in groups of four."
      pattern        = "UA[0-9]{2}( ?[0-9A-Z]{4}){6} ?[0-9A-Z]"
      action         = "ANONYMIZE"
      input_action   = "ANONYMIZE"
      input_enabled  = true
      output_action  = "ANONYMIZE"
      output_enabled = true
    }

    regexes_config {
      name        = "ua_rnokpp"
      description = "РНОКПП (ІПН): ten digits right after its name; ten digits alone are too common to mask."
      pattern     = "(РНОКПП|ІПН|ipn|rnokpp)[^0-9]{0,5}[0-9]{10}"
      action      = "ANONYMIZE"
    }
  }

  tags = {
    component = "govern"
  }
}

# A version is an immutable snapshot that the service calls; DRAFT changes with every apply.
# Any change of the guardrail replaces the version, so the version number always matches the code.
resource "aws_bedrock_guardrail_version" "rag" {
  guardrail_arn = aws_bedrock_guardrail.rag.guardrail_arn
  description   = "Version of the code in govern/guardrail.tf"

  lifecycle {
    replace_triggered_by = [aws_bedrock_guardrail.rag]
  }
}

# The optional grounding demo uses Classic, the default tier, and English questions.
# Standard supports Ukrainian. Keep the separate example off by default to limit usage
# until its threshold and cost are calibrated.
# In the service guardrail it would block correct Ukrainian answers.
resource "aws_bedrock_guardrail" "grounding" {
  count = var.enable_grounding_guardrail ? 1 : 0

  name                      = local.grounding_guardrail_name
  description               = "Contextual grounding and relevance of English answers of the course RAG service."
  blocked_input_messaging   = "Запит не пройшов перевірку."
  blocked_outputs_messaging = "Відповідь не спирається на документи бази знань."

  contextual_grounding_policy_config {
    filters_config {
      type      = "GROUNDING"
      threshold = var.grounding_threshold
    }
    filters_config {
      type      = "RELEVANCE"
      threshold = var.grounding_threshold
    }
  }

  tags = {
    component = "govern"
  }
}

resource "aws_bedrock_guardrail_version" "grounding" {
  count = var.enable_grounding_guardrail ? 1 : 0

  guardrail_arn = aws_bedrock_guardrail.grounding[0].guardrail_arn
  description   = "Version of the code in govern/guardrail.tf"

  lifecycle {
    replace_triggered_by = [aws_bedrock_guardrail.grounding[count.index]]
  }
}

# The hook for the RAG Lambda of Topic 9: it reads this parameter and passes the guardrail
# with every request. govern does not edit the rag stack.
resource "aws_ssm_parameter" "guardrail" {
  name        = local.guardrail_parameter
  description = "Guardrail of the RAG service: identifier and version."
  type        = "String"
  value = jsonencode({
    id      = aws_bedrock_guardrail.rag.guardrail_id
    arn     = aws_bedrock_guardrail.rag.guardrail_arn
    version = aws_bedrock_guardrail_version.rag.version
  })

  tags = {
    component = "govern"
  }
}
