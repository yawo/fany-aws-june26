// Custom rule authoring UI (Year 2).
// ponytail: stub for Year 2
//
// A stub component providing a YAML editor textarea with import/export
// buttons and a basic validation display. No backend integration yet.

import { useState } from "react";

const PLACEHOLDER_YAML = `# Custom rule definition
name: my_rule
description: Describe what this rule checks
conditions:
  - field: revenue_growth
    operator: ">"
    value: 0.15
actions:
  - flag: high_growth
    severity: info
`;

export function RuleEditor() {
  const [yaml, setYaml] = useState(PLACEHOLDER_YAML);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);

  const handleValidate = () => {
    // ponytail: stub for Year 2 — real validation will parse YAML and
    // check against the rule schema
    const errors: string[] = [];
    if (!yaml.trim()) {
      errors.push("Rule definition cannot be empty");
    }
    if (!yaml.includes("name:")) {
      errors.push("Rule must have a 'name' field");
    }
    if (!yaml.includes("conditions:")) {
      errors.push("Rule must have a 'conditions' field");
    }
    setValidationErrors(errors);
  };

  const handleImport = () => {
    // ponytail: stub for Year 2 — will open a file picker
    alert("Import from file: not yet implemented (Year 2)");
  };

  const handleExport = () => {
    // ponytail: stub for Year 2 — will trigger a download
    alert("Export to file: not yet implemented (Year 2)");
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Custom Rule Editor</h2>
      <p className="text-sm text-gray-600">
        Define custom analysis rules in YAML format.
      </p>

      <div className="flex gap-2">
        <button
          onClick={handleImport}
          className="px-3 py-1 text-sm border border-gray-300 rounded hover:bg-gray-50"
        >
          Import
        </button>
        <button
          onClick={handleExport}
          className="px-3 py-1 text-sm border border-gray-300 rounded hover:bg-gray-50"
        >
          Export
        </button>
        <button
          onClick={handleValidate}
          className="px-3 py-1 text-sm bg-blue-600 text-white rounded hover:bg-blue-700"
        >
          Validate
        </button>
      </div>

      <textarea
        value={yaml}
        onChange={(e) => setYaml(e.target.value)}
        className="w-full h-64 font-mono text-sm border border-gray-300 rounded p-3 focus:outline-none focus:ring-2 focus:ring-blue-500"
        placeholder="Enter YAML rule definition..."
        aria-label="YAML rule editor"
      />

      {validationErrors.length > 0 && (
        <div
          className="border border-red-200 bg-red-50 rounded p-3"
          role="alert"
          aria-label="Validation errors"
        >
          <h3 className="text-sm font-medium text-red-800">
            Validation Errors
          </h3>
          <ul className="mt-1 text-sm text-red-700 list-disc list-inside">
            {validationErrors.map((err, i) => (
              <li key={i}>{err}</li>
            ))}
          </ul>
        </div>
      )}

      {validationErrors.length === 0 && yaml.trim() && (
        <p className="text-sm text-green-700">
          Rule definition looks valid (full schema validation not yet
          implemented).
        </p>
      )}
    </div>
  );
}
