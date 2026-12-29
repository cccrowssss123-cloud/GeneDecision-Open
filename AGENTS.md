# Working on GeneDecision

## Research data

- Use synthetic examples for development, regression tests and any shared artifacts. Keep research work in a private directory outside the checkout. Never copy a private database into a code tree.
- Follow the data owner's authorizations for local research analysis and any specifically authorized OpenAI processing. Those permissions do not extend to GitHub, a search engine, another provider or an external logger.
- Never send unpublished research material to GitHub, including private repositories. Inputs, candidates, derived results, paths, identifiers, headers, metadata, manifests, screenshots, logs, reports, issue text, CI output and backups can all reveal research details. Keep credentials out of source, prompts, logs and artifacts.
- Review the entire staged diff and every staged file before committing. Check the path list, provenance of added examples, credentials, sensitive metadata and ignored local outputs. Review all outbound payloads separately. File extensions and ignore rules are not evidence of safety. Public releases require explicit owner approval.

## Product behavior

- Preserve the supplied identifiers, raw cells, locators, mapping variants, source bindings, failed declarations and uncertainty. An absent annotation or observation cannot establish a negative. Never invent thresholds, normalize identifiers silently or infer independence from row or table counts.
- Keep exploratory truth separate from scientific validation. Unknown QC, a declared failure and conflicting declarations must remain distinguishable. Every numeric result remains scientifically unverified.
- One table suffices. Additional runs contribute optional evidence through the existing union contract. Never require an intersection or create a gene score to order candidates.
- Keep human interpretation separate from Discovery. Require explicit confirmation of the hypothesis and scope, keep source references, use the approved decision service and preserve prior report versions. Obtain approval for changes to scientific truth semantics or scope.

## Validation

Run the default offline suite and the synthetic examples. For packaging changes, run the tests again against the installed wheel without a source tree. Test the native interface only in a separate fictional workspace. Do not contact a live provider during software development. Keep temporary material in the task directory and exclude workspaces, run output and build products from source commits.
