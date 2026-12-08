import tempfile
import unittest
from pathlib import Path
from scripts import native_route


class NativeArtifactContext(unittest.TestCase):
    def test_required_context_missing_blocks_but_prose_reference_only_diagnoses(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            spec = repo / 'spec.md'
            spec.write_text('---\ncontext:\n  - docs/design.md\n---\nSee [details](docs/optional.md).\n')
            with self.assertRaises(native_route.RouteValidationError) as caught:
                native_route.validate_artifact_context(repo, spec)
            self.assertEqual('docs/design.md', caught.exception.diagnostics[0]['path'])
            (repo / 'docs').mkdir()
            (repo / 'docs/design.md').write_text('design')
            diagnostics = native_route.validate_artifact_context(repo, spec)
            self.assertEqual('docs/optional.md', diagnostics[0]['path'])
            self.assertEqual('warning', diagnostics[0]['severity'])

    def test_required_context_cannot_escape_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            spec = repo / 'spec.md'
            spec.write_text('---\ncontext: [../outside.md]\n---\n')
            with self.assertRaises(native_route.RouteValidationError):
                native_route.validate_artifact_context(repo, spec)

    def test_native_yaml_block_list_without_indentation_is_required(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            spec = repo / 'spec.md'
            spec.write_text('---\ncontext:\n- docs/missing.md\nroute: oneshot\n---\n')
            with self.assertRaises(native_route.RouteValidationError):
                native_route.validate_artifact_context(repo, spec)

    def test_yaml_comments_and_quoted_path_punctuation(self):
        forms = [
            'context: design.md # required',
            'context: [design.md] # required',
            'context: [] # no dependencies',
            'context:\n  - design.md # required',
            'context: "design#one,two.md" # required',
            "context: ['design#one,two.md', design.md] # required",
            "context:\n- 'design#one,two.md' # required",
        ]
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            (repo / 'design.md').write_text('design')
            (repo / 'design#one,two.md').write_text('design')
            for form in forms:
                with self.subTest(form=form):
                    spec = repo / 'spec.md'
                    spec.write_text('---\n' + form + '\n---\n')
                    self.assertEqual([], native_route.validate_artifact_context(repo, spec))

    def test_native_project_root_prefix_resolves_without_rewriting_spec(self):
        forms = ["context: '{project-root}/docs/design.md'", 'context: {project-root}/docs/design.md',
                 "context: ['{project-root}/docs/design.md']", "context:\n  - '{project-root}/docs/design.md'"]
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            (repo / 'docs').mkdir()
            (repo / 'docs/design.md').write_text('design')
            spec = repo / 'spec.md'
            for form in forms:
                with self.subTest(form=form):
                    content = '---\n' + form + '\n---\n'
                    spec.write_text(content)
                    self.assertEqual([], native_route.validate_artifact_context(repo, spec))
                    self.assertEqual(content, spec.read_text())

    def test_project_root_escape_unknown_placeholder_and_external_link_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            (repo / 'external').symlink_to(repo.parent, target_is_directory=True)
            spec = repo / 'spec.md'
            for value in ('{unknown}/design.md', '{project-root}/../outside.md',
                          '{project-root}//etc/passwd', '{project-root}/external/outside.md'):
                with self.subTest(value=value):
                    spec.write_text("---\ncontext: ['" + value + "']\n---\n")
                    with self.assertRaises(native_route.RouteValidationError) as caught:
                        native_route.validate_artifact_context(repo, spec)
                    detail = caught.exception.diagnostics[0]
                    self.assertEqual(value, detail['path'])
                    self.assertIn('resolved_path', detail)

    def test_body_links_are_spec_relative_and_explicit_parent_paths_do_not_fall_back(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            (repo / 'docs').mkdir()
            (repo / 'docs/design.md').write_text('design')
            (repo / 'native').mkdir()
            spec = repo / 'native/spec.md'
            spec.write_text('---\ncontext: []\n---\nSee [design](../docs/design.md).\n')
            self.assertEqual([], native_route.validate_artifact_context(repo, spec))
            spec.write_text('---\ncontext: []\n---\nSee [legacy root](docs/design.md).\n')
            self.assertEqual([], native_route.validate_artifact_context(repo, spec))
            (repo / 'inside.md').write_text('must not mask escape')
            spec.write_text('---\ncontext: []\n---\nSee [escape](../../inside.md).\n')
            warnings = native_route.validate_artifact_context(repo, spec)
            self.assertEqual('warning', warnings[0]['severity'])
            self.assertEqual('PATH_OUTSIDE_REPOSITORY', warnings[0]['issue'])

    def test_malformed_or_unsupported_context_is_diagnostic(self):
        forms = ['context: [design.md', 'context: "design.md',
                 'context: {path: design.md}', 'context: [design.md,,other.md]',
                 'context: |\n  design.md', 'context:\n  path: design.md']
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            for form in forms:
                with self.subTest(form=form):
                    spec = repo / 'spec.md'
                    spec.write_text('---\n' + form + '\n---\n')
                    with self.assertRaises(native_route.RouteValidationError) as caught:
                        native_route.validate_artifact_context(repo, spec)
                    self.assertEqual('NATIVE_CONTEXT_INVALID', caught.exception.diagnostics[0]['code'])
