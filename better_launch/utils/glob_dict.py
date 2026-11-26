import copy
import fnmatch


def glob_dict(data: dict, pattern: str, invert: bool = False, strip: bool = True) -> dict:
    """Filter a nested dict by a glob pattern.

    Keys may contain slashes which are treated as path separators.

    This function supports wildcards both in dict keys and the provided pattern. * will match a single key part or skip a single pattern part. ** will consider the entire remaining branch as matching.

    **Note** that this function is destructive and will prune parts of the provided dictionary not matching pattern. Use `copy.deepcopy` if you want to keep your input dict untouched.

    Parameters
    ----------
    data : dict
        The input dictionary. Non-matching parts will be removed.
    pattern : str
        A glob-style pattern to select parts of the dictionary to keep.
    invert : bool, optional
        If True, only retain branches that do *not* match the provided pattern.
    strip : bool, optional
        If True, the matched qualifier prefix is removed from the keys of the returned dict.

    Returns
    -------
    dict
        The pruned input dict.
    """
    if not pattern or pattern in ("*", "**"):
        if invert:
            return {}
        return data

    def match(sub: dict, pat: list[str]) -> bool:
        """Recursively filter sub to only keep keys matching pat"""
        if not isinstance(sub, dict):
            # Leaf, valid only if pattern was fully consumed
            return not pat

        bad_keys = []
        renames = {}
        
        for key in list(sub.keys()):
            key_parts = [p for p in key.split("/") if p]
            survived, stripped_key = match_key_parts(sub, key, key_parts, pat)

            if invert:
                survived = not survived
            
            if not survived:
                bad_keys.append(key)
            elif strip and stripped_key != key:
                renames[key] = stripped_key
            
        for key in bad_keys:
            del sub[key]
        
        # Strip the matched qualifiers if desired
        for old, new in renames.items():
            value = sub.pop(old)
            if not new:
                if not isinstance(value, dict):
                    # Nothing left to strip
                    sub[old] = value
                    continue

                # The key matched entirely, so its content takes its place
                stripped = value
            else:
                stripped = {new: value}

            # Several keys may be stripped to the same remainder, merge instead of overwriting
            merged = deep_merge(sub, stripped)
            sub.clear()
            sub.update(merged)
        
        # Return True if content remaining
        return bool(sub)

    def match_key_parts(
        sub: dict, key: str, key_parts: list[str], pat: list[str]
    ) -> tuple[bool, str]:
        """Match key_parts against pat, then recurse into children with remaining pattern."""
        if not pat:
            # Pattern exhausted but key remains - no match
            return False, key

        # Consume key_parts against pat elements one by one
        candidates = consume(key_parts, pat)
        child = sub[key]

        for remaining_key, remaining_pat in candidates:
            if remaining_pat:
                continue

            # Pattern fully consumed: keep this node entirely
            if not remaining_key:
                return True, ""

            # Pat exhausted but key had extra parts (e.g. key "a/b", pattern "a"),
            # this is still a match
            if isinstance(child, dict):
                stripped = "/".join(remaining_key) if strip else key
                return True, stripped

        # Pattern still has elements: recurse into children
        if not isinstance(child, dict):
            return False, key

        for _, remaining_pat in candidates:
            if not remaining_pat:
                continue

            # Matching prunes the dict, so only apply it once we know which candidate works
            trial = copy.deepcopy(child)
            if match(trial, remaining_pat):
                sub[key] = trial
                return True, key

        return False, key

    def consume(
        key_parts: list[str], pat: list[str]
    ) -> list[tuple[list[str], list[str]]]:
        """Step through key_parts and pat, trying to match the two, then return all possible
        remainders of both. Returns an empty list if they don't match."""
        key_idx, pat_idx = 0, 0
        while key_idx < len(key_parts) and pat_idx < len(pat):
            sub_pat = pat[pat_idx]
            sub_key = key_parts[key_idx]

            if sub_pat == "**":
                # Big wildcard pattern matches any number of key parts
                return [
                    candidate
                    for i in range(key_idx, len(key_parts) + 1)
                    for candidate in consume(key_parts[i:], pat[pat_idx + 1 :])
                ]
            elif sub_key == "*" or fnmatch.fnmatch(sub_key, sub_pat):
                # fnmatch also handles the * sub-pattern
                key_idx += 1
                pat_idx += 1
            elif sub_key == "**":
                # Big wildcard key will consume the remaining pattern
                return [([], [])]
            else:
                # Mismatch
                return []

        # Either the pattern parts or the key parts were exhausted
        return [(key_parts[key_idx:], pat[pat_idx:])]

    match(data, [p for p in pattern.split("/") if p])
    return data


def deep_merge(base: dict, override: dict) -> dict:
    """Merge a (nested) override dict into a (nested) base dict. 

    After this operation the entirety of override will be part of base. All values will be assigned without any copies. This operation will alter the provided base dict. Use copy.deepcopy if you don't want this.

    Parameters
    ----------
    base : dict
        The dict into which the override will be merged.
    override : dict
        The override to merge into base.

    Returns
    -------
    dict
        The merged dict, which is the modified base dict.
    """
    result = dict(base)

    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = v

    return result


def merge_and_explode(*dicts: dict) -> dict:
    """Recursively merge any number of nested dicts.

    All keys (including those of nested dicts) must be strings. Compound keys (e.g. "a/b") are exploded into nested dicts first. Later dicts win on key conflicts at leaf level.

    Parameters:
    -----------
    dicts: dict
        The dictionaries to merge.

    Returns
    -------
    dict
        A dict which is the result of exploding and merging all input dicts.
    """

    # TODO should also handle wildcard dicts
    def explode(d: dict) -> dict:
        """Expand all compound keys into nested dicts."""
        result = {}

        for key, value in d.items():
            parts = [p for p in key.split("/") if p]
            child = explode(value) if isinstance(value, dict) else value
            top = parts[0]

            # Build nested dict from innermost out
            for part in reversed(parts[1:]):
                child = {part: child}

            if (
                top in result
                and isinstance(result[top], dict)
                and isinstance(child, dict)
            ):
                result[top] = merge_and_explode(result[top], child)
            else:
                result[top] = child

        return result

    exploded = [explode(d) for d in dicts]
    merged = exploded[0]
    for nxt in exploded[1:]:
        merged = deep_merge(merged, nxt)

    return merged
