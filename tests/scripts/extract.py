#!/usr/bin/env python3
"""Tests for the script to extract the schema of Property List files."""

import contextlib
import io
import logging
import os
import plistlib
import runpy
import sys
import unittest

import artifacts

from plistrc import resources
from plistrc.scripts import extract

from tests import test_lib


class _TestOSPath:
    """Operating system path functions with a fixed set of existing paths."""

    def __init__(self, existing_paths):
        """Initializes the path functions.

        Args:
          existing_paths (list[str]): paths that exist.
        """
        super().__init__()
        self._existing_paths = existing_paths
        self.dirname = os.path.dirname
        self.join = os.path.join

    # pylint: disable=invalid-name
    def exists(self, path):
        """Determines if a path exists.

        Args:
          path (str): path.

        Returns:
          bool: True if the path exists.
        """
        return path in self._existing_paths


class _TestOS:
    """Operating system module with test path functions."""

    def __init__(self, existing_paths):
        """Initializes the module.

        Args:
          existing_paths (list[str]): paths that exist.
        """
        super().__init__()
        self.path = _TestOSPath(existing_paths)


class _TestSchemaExtractorModule:
    """Schema extractor module with an extractor that records calls."""

    def __init__(self, results):
        """Initializes the module.

        Args:
          results (list[tuple[str, object]]): results of ExtractSchemas.
        """
        super().__init__()
        self.artifact_definitions = []
        self.formatted_schemas = []

        module = self

        # pylint: disable=unused-argument
        class TestExtractor:
            """Property list schema extractor for testing."""

            def __init__(self, artifact_definitions, mediator=None):
                """Initializes an extractor.

                Args:
                  artifact_definitions (str): path to the artifact definitions.
                  mediator (Optional[dfvfs.VolumeScannerMediator]): a volume
                      scanner mediator.
                """
                module.artifact_definitions.append(artifact_definitions)
                self.mediator = mediator

            def ExtractSchemas(self, path, options=None):
                """Extracts the test results.

                Args:
                  path (str): path of the source.
                  options (Optional[dfvfs.VolumeScannerOptions]): volume scanner
                      options.

                Yields:
                  tuple[str, object]: property list identifier and schema.
                """
                yield from results

            def FormatSchema(self, schema, output_format):
                """Formats a schema.

                Args:
                  schema (PropertyDefinition): schema.
                  output_format (str): output format.

                Returns:
                  str: formatted schema.
                """
                module.formatted_schemas.append((schema, output_format))
                return "formatted"

        # pylint: disable=invalid-name
        self.PropertyListSchemaExtractor = TestExtractor


class _InterruptingOutput(io.StringIO):
    """Output that raises KeyboardInterrupt when a schema is written."""

    def write(self, s):
        """Writes a string.

        Args:
          s (str): string.

        Returns:
          int: number of characters written.

        Raises:
          KeyboardInterrupt: if the string is a formatted schema.
        """
        if s.startswith("# PList-kb"):
            raise KeyboardInterrupt

        return super().write(s)


class ExtractScriptTest(test_lib.BaseTestCase):
    """Tests for the script to extract the schema of Property List files."""

    def setUp(self):
        """Makes preparations before running an individual test."""
        self._argv = sys.argv
        self._os = extract.os
        self._schema_extractor = extract.schema_extractor
        self._log_handlers = list(logging.root.handlers)
        self._log_level = logging.root.level

    def tearDown(self):
        """Cleans up after running an individual test."""
        sys.argv = self._argv
        extract.os = self._os
        extract.schema_extractor = self._schema_extractor
        logging.root.handlers = self._log_handlers
        logging.root.setLevel(self._log_level)

    def _RunMain(self, arguments, output=None):
        """Runs the Main function.

        Args:
          arguments (list[str]): command line arguments.
          output (Optional[io.StringIO]): standard output.

        Returns:
          tuple[int, str, str]: exit code, output and error output.
        """
        sys.argv = ["extract.py", *arguments]
        output = output or io.StringIO()

        with contextlib.redirect_stdout(output):
            with contextlib.redirect_stderr(io.StringIO()) as error_output:
                exit_code = extract.Main()

        return exit_code, output.getvalue(), error_output.getvalue()

    def _CreateSource(self, temporary_directory, value):
        """Creates a property list source file and empty artifact definitions.

        Args:
          temporary_directory (str): path of a temporary directory.
          value (dict[str, object]): content of the property list.

        Returns:
          list[str]: command line arguments.
        """
        definitions_path = os.path.join(temporary_directory, "artifacts")
        os.makedirs(definitions_path, exist_ok=True)

        source_path = os.path.join(temporary_directory, "test.plist")
        with open(source_path, "wb") as file_object:
            plistlib.dump(value, file_object)

        return ["--artifact_definitions", definitions_path, source_path]

    def testMain(self):
        """Tests the Main function."""
        with test_lib.TempDirectory() as temporary_directory:
            arguments = self._CreateSource(temporary_directory, {"key": "value"})

            with self.assertLogs(level="WARNING"):
                exit_code, output, _ = self._RunMain(arguments)

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            output,
            "# PList-kb property list schema.\n---\ntable: .\ncolumns:\n"
            "- name: key\n  value_type: string\n---\n",
        )

    def testMainWithOutputDirectory(self):
        """Tests the Main function with an output directory."""
        with test_lib.TempDirectory() as temporary_directory:
            output_path = os.path.join(temporary_directory, "output")

            # The same schema is written once, a different schema to a new file.
            for value in ({"a": 1}, {"a": 1}, {"b": 1}, {"b": 1}):
                arguments = self._CreateSource(temporary_directory, value)

                with self.assertLogs(level="WARNING"):
                    exit_code, output, _ = self._RunMain(
                        ["--output", output_path, *arguments]
                    )

                self.assertEqual(exit_code, 0)
                self.assertEqual(output, "")

            self.assertEqual(
                sorted(os.listdir(output_path)),
                ["test.plist.1.yaml", "test.plist.2.yaml"],
            )
            for filename, name in (
                ("test.plist.1.yaml", "a"),
                ("test.plist.2.yaml", "b"),
            ):
                path = os.path.join(output_path, filename)
                with open(path, "r", encoding="utf-8") as file_object:
                    self.assertIn(f"- name: {name:s}\n", file_object.read())

    def testMainWithOutputFile(self):
        """Tests the Main function with an output path that is a file."""
        with test_lib.TempDirectory() as temporary_directory:
            arguments = self._CreateSource(temporary_directory, {})
            output_path = arguments[-1]

            exit_code, output, _ = self._RunMain(["--output", output_path, *arguments])

        self.assertEqual(exit_code, 1)
        self.assertEqual(output, f"{output_path:s} must be a directory\n\n")

    def testMainWithEmptySchema(self):
        """Tests the Main function with an empty schema."""
        schema = resources.PropertyDefinition()
        test_module = _TestSchemaExtractorModule([("a", None), ("b", schema)])
        extract.schema_extractor = test_module

        exit_code, output, _ = self._RunMain(
            ["--artifact-definitions", "definitions", "source"]
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(output, "formatted\n")
        self.assertEqual(test_module.artifact_definitions, ["definitions"])
        self.assertEqual(test_module.formatted_schemas, [(schema, "yaml")])

    def testMainWithDefaultArtifactDefinitions(self):
        """Tests the Main function with the default artifact definitions."""
        package_path = os.path.join(os.path.dirname(artifacts.__file__), "data")
        system_path = os.path.join("/", "usr", "share", "artifacts")

        for existing_paths, expected_path in (
            ([package_path, system_path], package_path),
            ([system_path], system_path),
        ):
            test_module = _TestSchemaExtractorModule([])
            extract.schema_extractor = test_module
            extract.os = _TestOS(existing_paths)

            exit_code, _, _ = self._RunMain(["source"])

            self.assertEqual(exit_code, 0)
            self.assertEqual(test_module.artifact_definitions, [expected_path])

    def testMainWithoutArtifactDefinitions(self):
        """Tests the Main function without artifact definitions."""
        test_module = _TestSchemaExtractorModule([])
        extract.schema_extractor = test_module
        extract.os = _TestOS([])

        exit_code, output, _ = self._RunMain(["source"])

        self.assertEqual(exit_code, 1)
        self.assertTrue(
            output.startswith("Path to artifact definitions is missing.\n\n")
        )
        self.assertIn("usage: ", output)
        self.assertEqual(test_module.artifact_definitions, [])

    def testMainWithoutSource(self):
        """Tests the Main function without a source."""
        exit_code, output, _ = self._RunMain([])

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("Source value is missing.\n\n"))
        self.assertIn("usage: ", output)

    def testMainWithMissingSource(self):
        """Tests the Main function with a source that does not exist."""
        with test_lib.TempDirectory() as temporary_directory:
            arguments = self._CreateSource(temporary_directory, {})
            arguments[-1] = os.path.join(temporary_directory, "bogus")

            with self.assertLogs(level="WARNING"):
                exit_code, output, error_output = self._RunMain(arguments)

        self.assertEqual(exit_code, 1)
        self.assertEqual(output, "\n")
        self.assertTrue(error_output.startswith("[ERROR] "))
        self.assertIn(arguments[-1], error_output)

    def testMainWithKeyboardInterrupt(self):
        """Tests the Main function when interrupted by the user."""
        with test_lib.TempDirectory() as temporary_directory:
            arguments = self._CreateSource(temporary_directory, {"key": 1})

            with self.assertLogs(level="WARNING"):
                exit_code, output, error_output = self._RunMain(
                    arguments, output=_InterruptingOutput()
                )

        self.assertEqual(exit_code, 1)
        self.assertEqual(output, "\n")
        self.assertEqual(error_output, "Aborted by user.\n")

    def testRunAsScript(self):
        """Tests running the module as a script."""
        sys.argv = ["extract.py"]

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as context:
                runpy.run_path(extract.__file__, run_name="__main__")

        self.assertEqual(context.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
