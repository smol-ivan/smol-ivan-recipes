# Free plan: the compute scales to zero after 5 minutes of inactivity (fixed, not configurable),
# so nothing about suspension or autoscaling is set here. Stay within the free limits
# (100 CU-hours a month, 1 GB of storage, 10 branches per project).
resource "neon_project" "recipes" {
  name      = "smol-ivan-recipes-${var.environment}"
  org_id    = var.neon_org_id
  region_id = "aws-us-west-2"

  lifecycle {
    # The project holds the recipes: it must never be destroyed by accident.
    prevent_destroy = true
  }
}

# The project comes with a default role (neondb_owner) and database (neondb). The app uses
# its own role and database instead.
resource "neon_role" "app" {
  project_id = neon_project.recipes.id
  branch_id  = neon_project.recipes.branch.id
  name       = "recipes_app"
}

resource "neon_database" "recipes" {
  project_id = neon_project.recipes.id
  branch_id  = neon_project.recipes.branch.id
  name       = "recipes"
  owner_name = neon_role.app.name
}
