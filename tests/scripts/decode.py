#!/usr/bin/env python3
"""Tests for the script to decode NSKeyedArchiver encoded plists."""

import contextlib
import io
import json
import os
import plistlib
import runpy
import sys
import unittest

from dfdatetime import cocoa_time as dfdatetime_cocoa_time

from plistrc.scripts import decode

from tests import test_lib


class NSKeyedArchiverJSONEncoderTest(test_lib.BaseTestCase):
    """Tests for the JSON encoder for decoded NSKeyedArchiver encoded plists."""

    def testDefault(self):
        """Tests the default function."""
        test_encoder = decode.NSKeyedArchiverJSONEncoder()

        self.assertEqual(test_encoder.default(b"\xfb\xff"), "-_8=")

        cocoa_time = dfdatetime_cocoa_time.CocoaTime(timestamp=1.5)
        self.assertEqual(test_encoder.default(cocoa_time), 1.5)

        with self.assertRaises(TypeError):
            test_encoder.default(set())


class DecodeScriptTest(test_lib.BaseTestCase):
    """Tests for the script to decode NSKeyedArchiver encoded plists."""

    def setUp(self):
        """Makes preparations before running an individual test."""
        self._argv = sys.argv

    def tearDown(self):
        """Cleans up after running an individual test."""
        sys.argv = self._argv

    def _RunMain(self, arguments):
        """Runs the Main function.

        Args:
          arguments (list[str]): command line arguments.

        Returns:
          tuple[int, str]: exit code and output.
        """
        sys.argv = ["decode.py", *arguments]

        with contextlib.redirect_stdout(io.StringIO()) as output:
            exit_code = decode.Main()

        return exit_code, output.getvalue()

    def testMain(self):
        """Tests the Main function."""
        data = plistlib.dumps(
            {
                "$archiver": "NSKeyedArchiver",
                "$version": 100000,
                "$objects": [
                    "$null",
                    {"$class": plistlib.UID(2), "NS.time": 1.5},
                    {"$classname": "NSDate", "$classes": ["NSDate"]},
                    b"\x00\x01",
                ],
                "$top": {"date": plistlib.UID(1), "data": plistlib.UID(3)},
            },
            fmt=plistlib.PlistFormat.FMT_BINARY,
        )

        with test_lib.TempDirectory() as temporary_directory:
            path = os.path.join(temporary_directory, "test.plist")
            with open(path, "wb") as file_object:
                file_object.write(data)

            exit_code, output = self._RunMain([path])

        self.assertEqual(exit_code, 0)
        self.assertEqual(json.loads(output), {"date": 1.5, "data": "AAE="})

    def testMainWithUnsupportedPlist(self):
        """Tests the Main function with an unsupported plist."""
        with test_lib.TempDirectory() as temporary_directory:
            path = os.path.join(temporary_directory, "test.plist")
            with open(path, "wb") as file_object:
                plistlib.dump({"key": "value"}, file_object)

            exit_code, output = self._RunMain([path])

        self.assertEqual(exit_code, 1)
        self.assertEqual(output, "[WARNING] Unsupported plist: None None\n")

    def testMainWithoutSource(self):
        """Tests the Main function without a source."""
        exit_code, output = self._RunMain([])

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("Source file missing.\n\n"))
        self.assertIn("usage: ", output)

    def testRunAsScript(self):
        """Tests running the module as a script."""
        sys.argv = ["decode.py"]

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as context:
                runpy.run_path(decode.__file__, run_name="__main__")

        self.assertEqual(context.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
