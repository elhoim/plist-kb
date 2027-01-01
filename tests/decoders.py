#!/usr/bin/env python3
"""Tests for the property list decoders."""

import plistlib
import unittest

from dfdatetime import cocoa_time as dfdatetime_cocoa_time

from plistrc import decoders

from tests import test_lib


class NSKeyedArchiverDecoderTest(test_lib.BaseTestCase):
    """Tests for the decoder for NSKeyedArchiver encoded plists."""

    # pylint: disable=protected-access

    _OBJECTS_ARRAY = [
        "$null",
        {"$classname": "NSArray", "$classes": ["NSArray", "NSObject"]},
        {"$classname": "NSDictionary", "$classes": ["NSDictionary", "NSObject"]},
        "key",
        "value",
        {"$classes": ["NSObject"]},
        "",
    ]

    def testDecodeCompositeObject(self):
        """Tests the _DecodeCompositeObject function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {
            "$class": plistlib.UID(1),
            "Direct": 5,
            "Null": "$null",
            "Reference": plistlib.UID(4),
            "Again": {"CF$UID": 4},
            "Parent": plistlib.UID(3),
        }
        parent_objects = [3]
        composite_object = test_decoder._DecodeCompositeObject(
            plist_property, self._OBJECTS_ARRAY, parent_objects
        )
        self.assertEqual(
            composite_object,
            {"Direct": 5, "Null": None, "Reference": "value", "Again": "value"},
        )
        self.assertEqual(parent_objects, [3])

    def testDecodeNSArray(self):
        """Tests the _DecodeNSArray function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {
            "$class": plistlib.UID(1),
            "NS.objects": [
                plistlib.UID(4),
                plistlib.UID(3),
                plistlib.UID(0),
                plistlib.UID(4),
            ],
        }
        parent_objects = [3]
        ns_array = test_decoder._DecodeNSArray(
            plist_property, self._OBJECTS_ARRAY, parent_objects
        )
        self.assertEqual(ns_array, ["value", None, "value"])
        self.assertEqual(parent_objects, [3])

        with self.assertRaisesRegex(RuntimeError, "Missing NS.objects in NSArray"):
            test_decoder._DecodeNSArray(
                {"$class": plistlib.UID(1)}, self._OBJECTS_ARRAY, []
            )

        plist_property = {
            "$class": plistlib.UID(1),
            "NS.objects": [plistlib.UID(4), "bogus"],
        }
        with self.assertRaisesRegex(RuntimeError, r"Missing UID in NS.objects\[1\]"):
            test_decoder._DecodeNSArray(plist_property, self._OBJECTS_ARRAY, [])

    def testDecodeNSData(self):
        """Tests the _DecodeNSData function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {"$class": plistlib.UID(1), "NS.data": b"\x01\x02"}
        ns_data = test_decoder._DecodeNSData(plist_property, self._OBJECTS_ARRAY, [])
        self.assertEqual(ns_data, b"\x01\x02")

        with self.assertRaisesRegex(RuntimeError, "Missing NS.data"):
            test_decoder._DecodeNSData(
                {"$class": plistlib.UID(1)}, self._OBJECTS_ARRAY, []
            )

        plist_property = {"$class": plistlib.UID(1), "NS.data": "text"}
        with self.assertRaisesRegex(RuntimeError, "Unsupported type: .*str.*NS.data"):
            test_decoder._DecodeNSData(plist_property, self._OBJECTS_ARRAY, [])

    def testDecodeNSDate(self):
        """Tests the _DecodeNSDate function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {"$class": plistlib.UID(1), "NS.time": 600000000.5}
        ns_date = test_decoder._DecodeNSDate(plist_property, self._OBJECTS_ARRAY, [])
        self.assertIsInstance(ns_date, dfdatetime_cocoa_time.CocoaTime)
        self.assertEqual(ns_date.timestamp, 600000000.5)

        with self.assertRaisesRegex(RuntimeError, "Missing NS.time"):
            test_decoder._DecodeNSDate(
                {"$class": plistlib.UID(1)}, self._OBJECTS_ARRAY, []
            )

        plist_property = {"$class": plistlib.UID(1), "NS.time": 5}
        with self.assertRaisesRegex(RuntimeError, "Unsupported type: .*int.*NS.time"):
            test_decoder._DecodeNSDate(plist_property, self._OBJECTS_ARRAY, [])

    def testDecodeNSDictionary(self):
        """Tests the _DecodeNSDictionary function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = list(self._OBJECTS_ARRAY)
        objects_array.extend(["other", "parent"])

        plist_property = {
            "$class": plistlib.UID(2),
            "NS.keys": [plistlib.UID(3), plistlib.UID(7)],
            "NS.objects": [plistlib.UID(4), plistlib.UID(8)],
        }
        parent_objects = [8]
        ns_dictionary = test_decoder._DecodeNSDictionary(
            plist_property, objects_array, parent_objects
        )
        # The value that refers to a parent object is skipped.
        self.assertEqual(ns_dictionary, {"key": "value"})
        self.assertEqual(parent_objects, [8])

    def testDecodeNSDictionaryWithUnsupportedValues(self):
        """Tests the _DecodeNSDictionary function with unsupported values."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = list(self._OBJECTS_ARRAY)
        objects_array.append(7)

        key = plistlib.UID(3)
        value = plistlib.UID(4)

        test_cases = [
            ({"NS.objects": []}, "Missing NS.keys or NS.objects"),
            ({"NS.keys": []}, "Missing NS.keys or NS.objects"),
            ({"NS.keys": [key], "NS.objects": []}, "Mismatch between number"),
            ({"NS.keys": [], "NS.objects": [value]}, "Mismatch between number"),
            ({"NS.keys": ["a"], "NS.objects": [value]}, r"Missing UID in NS.keys\[0"),
            (
                {"NS.keys": [plistlib.UID(6)], "NS.objects": [value]},
                r"Missing NSDictionary.NS.keys\[0\] with UID: 6",
            ),
            (
                {"NS.keys": [plistlib.UID(7)], "NS.objects": [value]},
                r"Unsupported type: .*int.*NS.keys\[0\] with UID: 7",
            ),
            (
                {"NS.keys": [key], "NS.objects": ["a"]},
                r"Missing UID in NS.objects\[0\] property of NSDictionary.key",
            ),
        ]
        for values, expected_message in test_cases:
            plist_property = {"$class": plistlib.UID(2), **values}

            with self.assertRaisesRegex(RuntimeError, expected_message):
                test_decoder._DecodeNSDictionary(plist_property, objects_array, [])

    def testDecodeNSHashTable(self):
        """Tests the _DecodeNSHashTable function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = list(self._OBJECTS_ARRAY)
        objects_array.append({"Name": plistlib.UID(4), "Self": plistlib.UID(7)})

        plist_property = {"$class": plistlib.UID(1), "$1": plistlib.UID(7)}
        parent_objects = [2]
        ns_hash_table = test_decoder._DecodeNSHashTable(
            plist_property, objects_array, parent_objects
        )
        self.assertEqual(ns_hash_table, {"Name": "value"})
        self.assertEqual(parent_objects, [2])

        test_cases = [
            ({}, [], r"Missing \$1 in NSArray"),
            ({"$1": 5}, [], r"Unsupported NSArray.\$1 type: .*int"),
            ({"$1": plistlib.UID(7)}, [7], r"UID: 7 in parent objects"),
            ({"$1": plistlib.UID(6)}, [], r"Missing NSArray.\$1 with UID: 6"),
        ]
        for values, parent_objects, expected_message in test_cases:
            plist_property = {"$class": plistlib.UID(1), **values}

            with self.assertRaisesRegex(RuntimeError, expected_message):
                test_decoder._DecodeNSHashTable(
                    plist_property, objects_array, parent_objects
                )

    def testDecodeNSNull(self):
        """Tests the _DecodeNSNull function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        ns_null = test_decoder._DecodeNSNull({}, self._OBJECTS_ARRAY, [])
        self.assertIsNone(ns_null)

    def testDecodeNSObject(self):
        """Tests the _DecodeNSObject function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = [
            "$null",
            {
                "$classname": "NSMutableString",
                "$classes": ["NSMutableString", "NSString", "NSObject"],
            },
            {"$classname": "NSSet", "$classes": ["NSSet", "NSObject"]},
            {"$classname": "NSNull", "$classes": ["NSNull", "NSObject"]},
            {"$classname": "Custom", "$classes": ["Custom", "NSObject"]},
            "element",
        ]

        test_cases = [
            ({"$class": plistlib.UID(1), "NS.string": "text"}, "text"),
            ({"$class": plistlib.UID(2), "NS.objects": [plistlib.UID(5)]}, ["element"]),
            ({"$class": plistlib.UID(3)}, None),
            ({"$class": plistlib.UID(4), "Name": plistlib.UID(5)}, {"Name": "element"}),
        ]
        for plist_property, expected_object in test_cases:
            decoded_object = test_decoder._DecodeNSObject(
                plist_property, objects_array, []
            )
            self.assertEqual(decoded_object, expected_object)

    def testDecodeNSObjectWithClassNames(self):
        """Tests the _DecodeNSObject function with the supported class names."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        reference = plistlib.UID(2)

        test_cases = [
            ("NSArray", {"NS.objects": [reference]}, ["text"]),
            ("NSData", {"NS.data": b"data"}, b"data"),
            ("NSDictionary", {"NS.keys": [], "NS.objects": []}, {}),
            ("NSHashTable", {"$1": plistlib.UID(3)}, {"Name": "text"}),
            ("NSURL", {"NS.base": plistlib.UID(0), "NS.relative": reference}, "text"),
            (
                "NSUUID",
                {"NS.uuidbytes": bytes(16)},
                "00000000-0000-0000-0000-000000000000",
            ),
        ]
        for class_name, values, expected_object in test_cases:
            objects_array = [
                "$null",
                {"$classname": class_name, "$classes": [class_name, "NSObject"]},
                "text",
                {"Name": reference},
            ]
            plist_property = {"$class": plistlib.UID(1), **values}

            decoded_object = test_decoder._DecodeNSObject(
                plist_property, objects_array, []
            )
            self.assertEqual(decoded_object, expected_object, class_name)

    def testDecodeNSObjectWithUnsupportedClass(self):
        """Tests the _DecodeNSObject function with an unsupported class."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = [
            "$null",
            {},
            {"$classes": ["NSString"]},
            {"$classname": "NSString"},
            {"$classname": "Custom", "$classes": ["Custom"]},
        ]

        test_cases = [
            ({}, r"\$class property missing in NSObject"),
            ({"$class": 1}, r"Missing UID in \$class property of NSObject"),
            ({"$class": plistlib.UID(1)}, r"Missing NSObject.\$class with UID: 1"),
            ({"$class": plistlib.UID(2)}, r"\$classname property missing .* UID: 2"),
            ({"$class": plistlib.UID(3)}, r"\$classes property missing .* UID: 3"),
            ({"$class": plistlib.UID(4)}, "Missing callback for class: Custom"),
        ]
        for plist_property, expected_message in test_cases:
            with self.assertRaisesRegex(RuntimeError, expected_message):
                test_decoder._DecodeNSObject(plist_property, objects_array, [])

    def testDecodeNSString(self):
        """Tests the _DecodeNSString function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {"$class": plistlib.UID(1), "NS.string": "text"}
        ns_string = test_decoder._DecodeNSString(
            plist_property, self._OBJECTS_ARRAY, []
        )
        self.assertEqual(ns_string, "text")

        with self.assertRaisesRegex(RuntimeError, "Missing NS.string"):
            test_decoder._DecodeNSString(
                {"$class": plistlib.UID(1)}, self._OBJECTS_ARRAY, []
            )

        plist_property = {"$class": plistlib.UID(1), "NS.string": b"text"}
        with self.assertRaisesRegex(RuntimeError, "Unsupported type: .*bytes"):
            test_decoder._DecodeNSString(plist_property, self._OBJECTS_ARRAY, [])

    def testDecodeNSURL(self):
        """Tests the _DecodeNSURL function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = ["$null", "http://example.com", "path", ""]

        test_cases = [
            (1, 2, "http://example.com/path"),
            (0, 2, "path"),
            (0, 3, ""),
        ]
        for base_uid, relative_uid, expected_url in test_cases:
            plist_property = {
                "NS.base": plistlib.UID(base_uid),
                "NS.relative": plistlib.UID(relative_uid),
            }
            ns_url = test_decoder._DecodeNSURL(plist_property, objects_array, [])
            self.assertEqual(ns_url, expected_url)

    def testDecodeNSURLWithUnsupportedValues(self):
        """Tests the _DecodeNSURL function with unsupported values."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        objects_array = ["$null", "base", "", 7]
        base = plistlib.UID(1)

        test_cases = [
            ({"NS.relative": base}, "Missing NS.base or NS.relative"),
            ({"NS.base": base}, "Missing NS.base or NS.relative"),
            ({"NS.base": "a", "NS.relative": base}, "Missing UID in NS.base"),
            (
                {"NS.base": plistlib.UID(2), "NS.relative": base},
                "Missing NSURL.NS.base with UID: 2",
            ),
            (
                {"NS.base": plistlib.UID(3), "NS.relative": base},
                "Unsupported type: .*int.* in NSURL.NS.base with UID: 3",
            ),
            ({"NS.base": base, "NS.relative": "a"}, "Missing UID in NS.relative"),
            (
                {"NS.base": base, "NS.relative": plistlib.UID(3)},
                "Unsupported type: .*int.* in NSURL.NS.relative with UID: 3",
            ),
        ]
        for plist_property, expected_message in test_cases:
            with self.assertRaisesRegex(RuntimeError, expected_message):
                test_decoder._DecodeNSURL(plist_property, objects_array, [])

    def testDecodeNSUUID(self):
        """Tests the _DecodeNSUUID function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {"NS.uuidbytes": bytes(range(16))}
        ns_uuid = test_decoder._DecodeNSUUID(plist_property, [], [])
        self.assertEqual(ns_uuid, "00010203-0405-0607-0809-0a0b0c0d0e0f")

        with self.assertRaisesRegex(RuntimeError, "Missing NS.uuidbytes"):
            test_decoder._DecodeNSUUID({}, [], [])

        for size in (15, 17):
            with self.assertRaisesRegex(RuntimeError, "Unsupported NS.uuidbytes size"):
                test_decoder._DecodeNSUUID({"NS.uuidbytes": bytes(size)}, [], [])

    def testDecodeObject(self):
        """Tests the _DecodeObject function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        plist_property = {"$class": plistlib.UID(1), "NS.objects": []}
        decoded_object = test_decoder._DecodeObject(
            plist_property, self._OBJECTS_ARRAY, []
        )
        self.assertEqual(decoded_object, [])

        self.assertIsNone(test_decoder._DecodeObject("$null", [], []))
        self.assertEqual(test_decoder._DecodeObject("text", [], []), "text")
        self.assertEqual(test_decoder._DecodeObject({"a": 1}, [], []), {"a": 1})

    def testGetClassName(self):
        """Tests the _GetClassName function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        class_name = test_decoder._GetClassName(
            {"$class": plistlib.UID(1)}, self._OBJECTS_ARRAY
        )
        self.assertEqual(class_name, "NSArray")

        test_cases = [
            ({}, r"Missing \$class property"),
            ({"$class": 1}, r"Missing UID in \$class property"),
            ({"$class": plistlib.UID(6)}, "Missing class with UID: 6"),
            ({"$class": plistlib.UID(5)}, r"\$classname property missing .* UID: 5"),
        ]
        for plist_property, expected_message in test_cases:
            with self.assertRaisesRegex(RuntimeError, expected_message):
                test_decoder._GetClassName(plist_property, self._OBJECTS_ARRAY)

    def testGetPlistUID(self):
        """Tests the _GetPlistUID function."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        self.assertEqual(test_decoder._GetPlistUID(plistlib.UID(5)), 5)
        self.assertEqual(test_decoder._GetPlistUID({"CF$UID": 6}), 6)
        self.assertIsNone(test_decoder._GetPlistUID({"CF$UID": 6, "other": 1}))
        self.assertIsNone(test_decoder._GetPlistUID({"other": 1}))
        self.assertIsNone(test_decoder._GetPlistUID(7))

    def testDecode(self):
        """Tests the Decode function."""
        test_file_path = self._GetTestFilePath(["NSKeyedArchiver.plist"])
        self._SkipIfPathNotExists(test_file_path)

        test_decoder = decoders.NSKeyedArchiverDecoder()

        with open(test_file_path, "rb") as file_object:
            encoded_plist = plistlib.load(file_object)

        decoded_plist = test_decoder.Decode(encoded_plist)
        self.assertIsNotNone(decoded_plist)
        self.assertIn("MyString", decoded_plist)
        self.assertEqual(decoded_plist["MyString"], "Some string")

    def testDecodeTopObjects(self):
        """Tests the Decode function with various $top objects."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        root_item = {
            "$archiver": "NSKeyedArchiver",
            "$version": 100000,
            "$objects": ["$null", "value"],
            "$top": {"root": plistlib.UID(1)},
        }
        self.assertEqual(test_decoder.Decode(root_item), "value")

        root_item["$top"] = {"other": plistlib.UID(1)}
        self.assertEqual(test_decoder.Decode(root_item), {"other": "value"})

        root_item["$top"] = {"root": plistlib.UID(1), "number": 5}
        self.assertEqual(test_decoder.Decode(root_item), {"root": "value", "number": 5})

        del root_item["$top"]
        self.assertEqual(test_decoder.Decode(root_item), {})

        # A $top object that refers to itself is not decoded a second time.
        root_item["$objects"] = [
            "$null",
            {"$class": plistlib.UID(2), "NS.objects": [plistlib.UID(1)]},
            {"$classname": "NSArray", "$classes": ["NSArray"]},
        ]
        root_item["$top"] = {"root": plistlib.UID(1)}
        self.assertEqual(test_decoder.Decode(root_item), [])

    def testDecodeWithUnsupportedPlist(self):
        """Tests the Decode function with an unsupported plist."""
        test_decoder = decoders.NSKeyedArchiverDecoder()

        test_cases = [
            ([], "unsupported root item type: .*list"),
            ({"$version": 100000}, "Unsupported plist: None 100000"),
            ({"$archiver": "NSKeyedArchiver", "$version": 1}, "NSKeyedArchiver 1$"),
            (
                {
                    "$archiver": "NSKeyedArchiver",
                    "$version": 100000,
                    "$objects": ["$null", ""],
                    "$top": {"root": plistlib.UID(1)},
                },
                r'Missing \$top\["root"\] with UID: 1',
            ),
        ]
        for root_item, expected_message in test_cases:
            with self.assertRaisesRegex(RuntimeError, expected_message):
                test_decoder.Decode(root_item)

    def testIsEncoded(self):
        """Tests the IsEncoded function."""
        test_file_path = self._GetTestFilePath(["NSKeyedArchiver.plist"])
        self._SkipIfPathNotExists(test_file_path)

        test_decoder = decoders.NSKeyedArchiverDecoder()

        with open(test_file_path, "rb") as file_object:
            encoded_plist = plistlib.load(file_object)

        result = test_decoder.IsEncoded(encoded_plist)
        self.assertTrue(result)

        self.assertFalse(test_decoder.IsEncoded([]))
        self.assertFalse(
            test_decoder.IsEncoded({"$archiver": "Other", "$version": 100000})
        )
        self.assertFalse(
            test_decoder.IsEncoded({"$archiver": "NSKeyedArchiver", "$version": 1})
        )


if __name__ == "__main__":
    unittest.main()
