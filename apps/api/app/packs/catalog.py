"""Versioned built-in packs; definitions are data, executors stay in the code registry."""

PACKS = {
    "editorial-operations": {
        "version": "1.0.0",
        "name": "Editorial operations",
        "business_outcome": "Prepare structured editorial intake records for the existing content workflow.",
        "required_tools": ["data.select_fields", "data.merge_objects"],
        "allowed_scopes": ["workflow.data.read", "workflow.data.write"],
        "workflows": [{
            "slug": "editorial-intake-normalizer",
            "name": "Editorial intake normalizer",
            "input_schema": {"type": "object", "required": ["story"], "properties": {"story": {"type": "object"}}, "additionalProperties": False},
            "output_schema": {"type": "object"},
            "graph": {"start": "project", "steps": [
                {"id": "project", "type": "tool", "tool": "data.select_fields", "input": {"object": "$input.story", "fields": ["title", "source_url", "publisher", "published_at", "evidence"]}, "next": "end"},
                {"id": "end", "type": "end", "output_from": "project"},
            ]},
        }],
    },
    "education-catalog": {
        "version": "1.0.0",
        "name": "Education catalog",
        "business_outcome": "Normalize public college and program records while retaining supplied evidence.",
        "required_tools": ["education.normalize_college"],
        "allowed_scopes": ["education.records.write"],
        "workflows": [{
            "slug": "college-record-normalizer",
            "name": "College record normalizer",
            "input_schema": {"type": "object", "required": ["record"], "properties": {"record": {"type": "object"}}, "additionalProperties": False},
            "output_schema": {"type": "object"},
            "graph": {"start": "normalize", "steps": [
                {"id": "normalize", "type": "tool", "tool": "education.normalize_college", "input": {"record": "$input.record"}, "next": "end"},
                {"id": "end", "type": "end", "output_from": "normalize"},
            ]},
        }],
    },
}
