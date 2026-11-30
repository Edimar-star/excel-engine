from engine.exceptions import ValidationError

REQUIRED_TOP_LEVEL_KEYS = {"sources", "outputs"}

def validate_schema(config: dict):
    if not isinstance(config, dict):
        raise ValidationError("Config must be a dictionary")

    missing = REQUIRED_TOP_LEVEL_KEYS - config.keys()
    if missing:
        raise ValidationError(f"Missing top-level keys: {missing}")

    for output in config["outputs"]:
        # --------------------------------------------------
        # Output level
        # --------------------------------------------------
        if "name" not in output:
            raise ValidationError("Each output must have a name")

        if "target" not in output:
            raise ValidationError(
                f"Output '{output.get('name')}' must define target"
            )

        target = output["target"]

        if "path" not in target:
            raise ValidationError(
                f"Output '{output['name']}': target.path is required"
            )

        write_mode = target.get("write_mode", "overwrite")
        if write_mode not in {"overwrite", "append"}:
            raise ValidationError(
                f"Output '{output['name']}': invalid write_mode '{write_mode}'"
            )

        # --------------------------------------------------
        # Template rules
        # --------------------------------------------------
        template = output.get("template")

        if write_mode == "append" and template:
            raise ValidationError(
                f"Output '{output['name']}': template is not allowed when write_mode=append"
            )

        if template:
            if "path" not in template:
                raise ValidationError(
                    f"Output '{output['name']}': template.path is required"
                )

        # --------------------------------------------------
        # Columns
        # --------------------------------------------------
        if "columns" not in output or not output["columns"]:
            raise ValidationError(
                f"Output '{output['name']}': columns must be defined"
            )

        for col in output["columns"]:
            if "name" not in col:
                raise ValidationError(
                    f"Output '{output['name']}': column without name"
                )

            if "steps" not in col or not col["steps"]:
                raise ValidationError(
                    f"Output '{output['name']}': column '{col['name']}' must have steps"
                )

            # --------------------------------------------------
            # Steps
            # --------------------------------------------------
            for step in col["steps"]:
                if "id" not in step:
                    raise ValidationError(
                        f"Output '{output['name']}', column '{col['name']}': step missing id"
                    )

                if "operation" not in step:
                    raise ValidationError(
                        f"Output '{output['name']}', column '{col['name']}': step '{step['id']}' missing operation"
                    )

                input_cfg = step.get("input")
                if input_cfg:
                    if "dataset" in input_cfg:
                        start_row = input_cfg.get("start_row", 0)
                        if not isinstance(start_row, int) or start_row < 0:
                            raise ValidationError(
                                f"Step '{step['id']}': input.start_row must be >= 0"
                            )
