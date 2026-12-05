<!--
Copyright (c) Meta Platforms, Inc. and affiliates.

This source code is licensed under the MIT license found in the
LICENSE file in the root directory of this source tree.
-->

# Provenance and release gates

`TREE.json` inventories the reader. Its root is a clean extracted tree. The manifest is itself anchored by its independently supplied SHA-256; it cannot authenticate a replacement manifest. `REPLAY.json` declares which recorded paths are supplied to each producer. The recorded-input tree is separately anchored and never overlaid on the reader. Temporary files inherit neither the original extraction nor the frozen answer.

The producer scripts come from the original recorded-data analyses. Changes to their source are limited to root rebinding, descriptions, and non-scientific path labels. The original five measured claim fields and claim identities remain the comparison contract. The small bundled test inputs are projections of eight exact study rows; the inputs and comparands come from separate original sources and omit provenance and note fields that are not consumed by the test. They are not substitutes for the archived input bundle.

The corpus can include captured prompt text, workspace content, and frozen schema details. It remains private. No command text from the records is executed. Some recorded field keys and claim IDs are part of the scientific record. Their bytes have not been rewritten to make an anonymity claim. Publication requires a resolution for those identifiers and the retained attribution; this review package is not identity-free. Prior pre-registrations and standalone manuscript delivery remain outside this reader.
