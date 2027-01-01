#!/usr/bin/env python3
"""Tests for the Property List file schema extractor."""

import datetime
import io
import os
import plistlib
import struct
import unittest

import artifacts

from dfdatetime import cocoa_time as dfdatetime_cocoa_time

from plistrc import resources
from plistrc import schema_extractor

from tests import test_lib

_ARTIFACT_DEFINITIONS = """\
name: TestFile
doc: Test file.
sources:
- type: FILE
  attributes: {paths: ['/Library/Preferences/test.plist']}
supported_os: [Darwin]
---
name: TestUserFile
doc: Test file in a home directory.
sources:
- type: PATH
  attributes: {paths: ['%%users.homedir%%/*/Deep/user.plist']}
supported_os: [Darwin]
---
name: TestDirectory
doc: Test directory.
sources:
- type: DIRECTORY
  attributes:
    paths: ['\\Data\\Directory.plist']
    separator: '\\'
supported_os: [Windows]
---
name: TestCommand
doc: Test command.
sources:
- type: COMMAND
  attributes: {cmd: test, args: []}
supported_os: [Darwin]
"""

_PROPERTY_LIST_DEFINITIONS = """\
artifact_definition: TestCommand
property_list_identifier: command
---
artifact_definition: TestFile
property_list_identifier: file
---
artifact_definition: TestUserFile
property_list_identifier: user
---
artifact_definition: TestDirectory
property_list_identifier: directory
---
artifact_definition: TestMissing
property_list_identifier: missing
"""


def _CreatePropertyDefinition(value_type, name=None, key_path=None, schema=None):
    """Creates a property definition.

    Args:
      value_type (str): value type.
      name (Optional[str]): name.
      key_path (Optional[str]): key path.
      schema (Optional[list[PropertyDefinition]]): schema.

    Returns:
      PropertyDefinition: property definition.
    """
    property_definition = resources.PropertyDefinition()
    property_definition.key_path = key_path
    property_definition.name = name
    property_definition.schema = schema or []
    property_definition.value_type = value_type
    return property_definition


def _WriteFile(path, data):
    """Writes a test file.

    Args:
      path (str): path of the file.
      data (bytes): content of the file.
    """
    with open(path, "wb") as file_object:
        file_object.write(data)


class PropertyListSchemaExtractorTest(test_lib.BaseTestCase):
    """Tests for the Property List file schema extractor."""

    # pylint: disable=protected-access

    _ARTIFACT_DEFINITIONS_PATH = os.path.join(
        os.path.dirname(artifacts.__file__), "data"
    )
    if not os.path.isdir(_ARTIFACT_DEFINITIONS_PATH):
        _ARTIFACT_DEFINITIONS_PATH = os.path.join("/", "usr", "share", "artifacts")

    def _CreateTestExtractor(self, temporary_directory):
        """Creates an extractor with test artifact and property list definitions.

        Args:
          temporary_directory (str): path of a temporary directory.

        Returns:
          PropertyListSchemaExtractor: extractor.
        """
        artifacts_path = os.path.join(temporary_directory, "artifacts.yaml")
        _WriteFile(artifacts_path, _ARTIFACT_DEFINITIONS.encode("utf-8"))

        definitions_path = os.path.join(temporary_directory, "definitions.yaml")
        _WriteFile(definitions_path, _PROPERTY_LIST_DEFINITIONS.encode("utf-8"))

        class TestExtractor(schema_extractor.PropertyListSchemaExtractor):
            """Extractor with test property list definitions."""

            _PROPERTY_LIST_DEFINITIONS_FILE = definitions_path

        with self.assertLogs(level="WARNING") as log_context:
            test_extractor = TestExtractor(artifacts_path)

        self.assertEqual(
            log_context.output,
            ["WARNING:root:Unknown artifact definition: TestMissing"],
        )
        return test_extractor

    def testInitialize(self):
        """Tests the __init__ function."""
        test_extractor = schema_extractor.PropertyListSchemaExtractor(
            self._ARTIFACT_DEFINITIONS_PATH
        )
        self.assertIsNotNone(test_extractor)

    def testInitializeWithDirectory(self):
        """Tests the __init__ function with a directory of definitions."""
        with test_lib.TempDirectory() as temporary_directory:
            path = os.path.join(temporary_directory, "artifacts.yaml")
            _WriteFile(path, _ARTIFACT_DEFINITIONS.encode("utf-8"))

            with self.assertLogs(level="WARNING"):
                test_extractor = schema_extractor.PropertyListSchemaExtractor(
                    temporary_directory
                )

        definition = test_extractor._artifacts_registry.GetDefinitionByName("TestFile")
        self.assertIsNotNone(definition)

    def testInitializeWithoutDefinitions(self):
        """Tests the __init__ function without artifact definitions."""
        with test_lib.TempDirectory() as temporary_directory:
            path = os.path.join(temporary_directory, "bogus")

            for artifact_definitions in (None, path):
                with self.assertLogs(level="WARNING"):
                    test_extractor = schema_extractor.PropertyListSchemaExtractor(
                        artifact_definitions
                    )

                self.assertEqual(test_extractor._known_property_list_definitions, {})

    def testCheckByteOrderMark(self):
        """Tests the _CheckByteOrderMark function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        test_cases = [
            (b"\x00\x00\xfe\xff\x00", (4, "utf-32-be")),
            (b"\xff\xfe\x00\x00<", (4, "utf-32-le")),
            (b"\xfe\xff\x00<", (2, "utf-16-be")),
            (b"\xff\xfe<\x00", (2, "utf-16-le")),
            (b"\xef\xbb\xbf<", (3, "utf-8")),
            (b"<?xml ", (0, "ascii")),
        ]
        for data, expected_result in test_cases:
            result = test_extractor._CheckByteOrderMark(data)
            self.assertEqual(result, expected_result)

    def testCheckSignature(self):
        """Tests the _CheckSignature function."""
        test_extractor = schema_extractor.PropertyListSchemaExtractor(
            self._ARTIFACT_DEFINITIONS_PATH
        )

        file_object = io.BytesIO(b"bplist0")
        result = test_extractor._CheckSignature(file_object)
        self.assertTrue(result)

        file_object = io.BytesIO(b"\xff" * 16)
        result = test_extractor._CheckSignature(file_object)
        self.assertFalse(result)

        self.assertFalse(test_extractor._CheckSignature(None))

    def testCheckSignatureOfXML(self):
        """Tests the _CheckSignature function with XML property lists."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        xml_data = '<?xml version="1.0"?><plist></plist>'

        test_cases = [
            (xml_data.encode("ascii"), True),
            (f"{xml_data:s}\r\n".encode("ascii"), True),
            (b"\xef\xbb\xbf" + xml_data.encode("utf-8"), True),
            (b"\xfe\xff" + xml_data.encode("utf-16-be"), True),
            (b"\xff\xfe" + xml_data.encode("utf-16-le"), True),
            (b'<?xml version="1.0"?><plist>', False),
            (b"<plist></plist>", False),
            (b"  text", False),
        ]
        for data, expected_result in test_cases:
            result = test_extractor._CheckSignature(io.BytesIO(data))
            self.assertEqual(result, expected_result, data)

    def testFormatSchema(self):
        """Tests the FormatSchema function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        schema = test_extractor._GetPropertyListSchemaFromItem(
            {
                "f": [{"g": None}, {"g": None}],
                "b": [1, "text", 2],
                "a": {"d": b"", "c": 1.5},
                "e": [],
                "h": {},
            },
            [""],
        )

        expected_output = "\n".join(
            [
                "# PList-kb property list schema.",
                "---",
                "table: .",
                "columns:",
                "- name: a",
                "  value_type: dict",
                "- name: b",
                "  value_type: array[int,string]",
                "- name: e",
                "  value_type: array[]",
                "- name: f",
                "  value_type: array[dict]",
                "- name: h",
                "  value_type: dict",
                "---",
                "table: .a",
                "columns:",
                "- name: c",
                "  value_type: real",
                "- name: d",
                "  value_type: data",
                "---",
                "table: .f",
                "columns:",
                "- name: g",
                "  value_type: null",
                "---",
            ]
        )
        output_text = test_extractor.FormatSchema(schema, "yaml")
        self.assertEqual(output_text, expected_output)

        with self.assertRaisesRegex(RuntimeError, "Unsupported output format: text"):
            test_extractor.FormatSchema(schema, "text")

    def testGetDictPropertyDefinitions(self):
        """Tests the _GetDictPropertyDefinitions function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        inner_dict = _CreatePropertyDefinition("dict")
        array = _CreatePropertyDefinition("array", schema=[inner_dict])
        string = _CreatePropertyDefinition("string")
        root = _CreatePropertyDefinition("dict", schema=[string, array])

        definitions = list(test_extractor._GetDictPropertyDefinitions(root))
        self.assertEqual(definitions, [root, inner_dict])

        definitions = list(test_extractor._GetDictPropertyDefinitions(array))
        self.assertEqual(definitions, [inner_dict])

    def testGetPropertyListIdentifier(self):
        """Tests the _GetPropertyListIdentifier function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        test_cases = [
            (["", "Library", "Preferences", "test.plist"], "file"),
            (["", "root", "LIBRARY", "preferences", "TEST.plist"], "file"),
            (["", "Other", "Preferences", "test.plist"], None),
            (["Preferences", "test.plist"], None),
            (["", "home", "name", "Deep", "user.plist"], "user"),
            (["", "home", "name", "Flat", "user.plist"], None),
            (["", "Data", "Directory.plist"], "directory"),
            (["", "command"], None),
        ]
        for path_segments, expected_identifier in test_cases:
            identifier = test_extractor._GetPropertyListIdentifier(path_segments)
            self.assertEqual(identifier, expected_identifier, path_segments)

    def testGetPropertyListKeyPath(self):
        """Tests the _GetPropertyListKeyPath function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        key_path = test_extractor._GetPropertyListKeyPath(["", "a", "b"])
        self.assertEqual(key_path, ".a.b")

    def testGetPropertyListSchemaFromItem(self):
        """Tests the _GetPropertyListSchemaFromItem function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        schema = test_extractor._GetPropertyListSchemaFromItem(
            {"a": [{"b": "text"}]}, [""]
        )
        self.assertEqual((schema.value_type, schema.key_path), ("dict", ""))
        self.assertEqual(len(schema.schema), 1)

        array = schema.schema[0]
        self.assertEqual(
            (array.name, array.value_type, array.key_path), ("a", "array", ".a")
        )
        self.assertEqual(len(array.schema), 1)

        element = array.schema[0]
        self.assertEqual((element.value_type, element.key_path), ("dict", ".a"))
        self.assertEqual(
            [(value.name, value.value_type) for value in element.schema],
            [("b", "string")],
        )

        with self.assertRaisesRegex(RuntimeError, "Unsupported value type"):
            test_extractor._GetPropertyListSchemaFromItem({"a": object()}, [""])

    def testGetPropertyListValueType(self):
        """Tests the _GetPropertyListValueType function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        test_cases = [
            (None, "null"),
            (b"", "data"),
            ({}, "dict"),
            (1.0, "real"),
            (1, "int"),
            ([], "array"),
            ("", "string"),
            (plistlib.UID(1), "UID"),
            (datetime.datetime(2020, 1, 2), "date"),
            (dfdatetime_cocoa_time.CocoaTime(timestamp=1.0), "date"),
        ]
        for item, expected_value_type in test_cases:
            value_type = test_extractor._GetPropertyListValueType(item)
            self.assertEqual(value_type, expected_value_type)

        with self.assertRaisesRegex(RuntimeError, "Unsupported value type: .*set"):
            test_extractor._GetPropertyListValueType(set())

    def testGetDisplayPath(self):
        """Tests the GetDisplayPath function."""
        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

        display_path = test_extractor.GetDisplayPath(["", "a\x01", "b"])
        self.assertEqual(display_path, "/a\\x01/b")

        display_path = test_extractor.GetDisplayPath(["", "a"], data_stream_name="s\n")
        self.assertEqual(display_path, "/a:s\\x0a")

        self.assertEqual(test_extractor.GetDisplayPath([""]), "/")

    def testExtractSchemas(self):
        """Tests the ExtractSchemas function."""
        xml_data = plistlib.dumps({"xml": 1}, fmt=plistlib.PlistFormat.FMT_XML)
        archive_data = plistlib.dumps(
            {
                "$archiver": "NSKeyedArchiver",
                "$version": 100000,
                "$objects": ["$null", {"decoded": "value"}],
                "$top": {"root": plistlib.UID(1)},
            },
            fmt=plistlib.PlistFormat.FMT_BINARY,
        )

        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

            source_path = os.path.join(temporary_directory, "source")
            preferences_path = os.path.join(source_path, "Library", "Preferences")
            os.makedirs(preferences_path)

            _WriteFile(os.path.join(preferences_path, "test.plist"), xml_data)
            _WriteFile(os.path.join(source_path, "archive.plist"), archive_data)
            _WriteFile(os.path.join(source_path, "skipped.nib"), xml_data)
            _WriteFile(os.path.join(source_path, "text.txt"), b"Not a property list")
            # Smaller than the minimum file size.
            _WriteFile(os.path.join(source_path, "small.plist"), b"bplist0")

            with self.assertLogs(level="WARNING") as log_context:
                results = dict(test_extractor.ExtractSchemas(source_path))

        self.assertEqual(sorted(results), ["archive.plist", "file"])
        self.assertEqual([value.name for value in results["file"].schema], ["xml"])
        self.assertEqual(
            [value.name for value in results["archive.plist"].schema], ["decoded"]
        )
        self.assertEqual(len(log_context.output), 1)
        self.assertIn(
            "Unable to determine known property list identifier",
            log_context.output[0],
        )

    def testExtractSchemasWithFileSizeLimits(self):
        """Tests the ExtractSchemas function with file size limits."""
        data = plistlib.dumps({"key": 1}, fmt=plistlib.PlistFormat.FMT_BINARY)
        data_size = len(data)

        with test_lib.TempDirectory() as temporary_directory:
            path = os.path.join(temporary_directory, "test.plist")
            _WriteFile(path, data)

            test_extractor = self._CreateTestExtractor(temporary_directory)

            test_cases = [
                (data_size, data_size, 1),
                (data_size + 1, data_size + 1, 0),
                (8, data_size - 1, 0),
            ]
            for minimum_size, maximum_size, expected_number_of_results in test_cases:
                # pylint: disable=invalid-name
                test_extractor._MINIMUM_FILE_SIZE = minimum_size
                test_extractor._MAXIMUM_FILE_SIZE = maximum_size

                if expected_number_of_results:
                    with self.assertLogs(level="WARNING"):
                        results = list(test_extractor.ExtractSchemas(path))
                else:
                    results = list(test_extractor.ExtractSchemas(path))

                self.assertEqual(len(results), expected_number_of_results)

    def testExtractSchemasWithDecodeError(self):
        """Tests the ExtractSchemas function with a NSKeyedArchiver decode error."""
        data = plistlib.dumps(
            {
                "$archiver": "NSKeyedArchiver",
                "$version": 100000,
                "$objects": ["$null", ""],
                "$top": {"root": plistlib.UID(1)},
            },
            fmt=plistlib.PlistFormat.FMT_BINARY,
        )

        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

            path = os.path.join(temporary_directory, "archive.plist")
            _WriteFile(path, data)

            with self.assertLogs(level="WARNING") as log_context:
                results = list(test_extractor.ExtractSchemas(path))

        self.assertIn("ERROR:root:Unable to decode", log_context.output[0])
        self.assertIn('Missing $top["root"] with UID: 1.', log_context.output[0])

        # The schema of the encoded property list is returned instead.
        self.assertEqual(len(results), 1)
        self.assertEqual(
            sorted(value.name for value in results[0][1].schema),
            ["$archiver", "$objects", "$top", "$version"],
        )

    def testExtractSchemasWithoutBasePathSpecifications(self):
        """Tests the ExtractSchemas function without base path specifications."""
        # A storage media image with a master boot record that defines a single
        # partition, of 16 sectors starting at sector 1, without a file system.
        data = bytearray(64 * 1024)
        data[446:462] = struct.pack("<B3sB3sII", 0, b"", 0x07, b"", 1, 16)
        data[510:512] = b"\x55\xaa"

        with test_lib.TempDirectory() as temporary_directory:
            test_extractor = self._CreateTestExtractor(temporary_directory)

            path = os.path.join(temporary_directory, "image.raw")
            _WriteFile(path, bytes(data))

            with self.assertLogs(level="WARNING") as log_context:
                results = list(test_extractor.ExtractSchemas(path))

        self.assertEqual(results, [])
        self.assertEqual(
            log_context.output,
            [
                f"WARNING:root:Unable to determine base path specifications from: "
                f"{path:s}"
            ],
        )


if __name__ == "__main__":
    unittest.main()
