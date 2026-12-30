@PLT-315 @UC-PLT-139 @PLT-FS-90 @PLT-F189 @p0
Feature: Select free CI runner by repository visibility
  As the owner of demo-camunda-k8s
  I want CI jobs to select runners from repository visibility
  So public runs use free ubuntu-latest and private runs restore free self-hosted runners

  @p0 @public @happy
  Scenario: Public repo uses ubuntu-latest even with CI_RUNNER set
    Given repository visibility is "public" and variable "CI_RUNNER" is "fbx-ci"
    When GitHub Actions evaluates runs-on for ci.yml (1 job)
    Then the job resolves to "ubuntu-latest" unwrapped from any self-hosted list
    And zero listed jobs target a self-hosted or paid runner

  @p0 @private @happy
  Scenario: Private repo restores the free self-hosted runner
    Given repository visibility is "private"
    When GitHub Actions evaluates runs-on for ci.yml (1 job)
    Then the job resolves to ["self-hosted", "linux", "copur-free"]
    And repository variables and runner registrations stay unchanged

  @p0 @gates @negative
  Scenario: Existing gates, tests, and triggers remain intact
    Given ci.yml is audited
    When the runner guardrail and Cucumber suites execute
    Then zero listed jobs select self-hosted while public
    And all triggers, gates, tests, journey tests, check names, coverage, and security scans remain intact
