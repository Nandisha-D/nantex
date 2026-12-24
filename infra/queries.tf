locals {
  queries = {
    "documents-per-day" = "filter event = 'compile' and status = 'ok' | stats count(*) as compiles, sum(document = 'resume') as resumes, count_distinct(user) as users by datefloor(@timestamp, 1d) as day | sort day desc"
    "outcomes-per-day"  = "filter event = 'compile' | stats count(*) as requests by datefloor(@timestamp, 1d) as day, status | sort day desc"
    "speed"             = "filter event = 'compile' and ispresent(compile_ms) | stats count(*) as compiles, pct(total_ms, 50) as p50, pct(total_ms, 95) as p95, max(total_ms) as slowest by engine, cold_start"
    "limited-users"     = "filter event = 'compile' and status = 'limited' | stats count(*) as refusals by user, limit | sort refusals desc"
    "versions-in-use"   = "filter event = 'compile' | stats count(*) as compiles, count_distinct(user) as users by client_version, source | sort compiles desc"
  }
}

resource "aws_cloudwatch_query_definition" "compiler" {
  for_each        = local.queries
  name            = "nantex/${each.key}"
  log_group_names = [aws_cloudwatch_log_group.compiler.name]
  query_string    = each.value
}
