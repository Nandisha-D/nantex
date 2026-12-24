variable "aws_profile" {
  type    = string
  default = "personal"
}

variable "aws_region" {
  description = "The organization's policy denies compute in every other region."
  type        = string
  default     = "ap-southeast-2"
}

variable "domain" {
  description = "Built into released CLIs, so it cannot change once it is their default."
  type        = string
  default     = "tex.nandish.online"
}

variable "budget_email" {
  description = "Where the budget alert goes."
  type        = string
}

variable "limits" {
  description = "Compiles allowed per user and for everyone together."
  type = object({
    per_minute    = optional(number, 50)
    per_day       = optional(number, 200)
    total_per_day = optional(number, 1000)
  })
  default = {}
}

variable "github_subjects" {
  description = "GitHub OIDC subjects that may deploy: main only, in both of GitHub's subject formats."
  type        = list(string)
  default = [
    "repo:Nandisha-D/nantex:ref:refs/heads/main",
    "repo:Nandisha-D@175620897/nantex@1242850344:ref:refs/heads/main",
  ]
}
