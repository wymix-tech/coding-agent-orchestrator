"""Navigate initial native implementation without satisfying review obligations."""


def initial_implementation_pending(repo, work):
    """Read native implementation facts without constructing navigation."""
    sdd = work.get('sdd') or {}
    if (work.get('lifecycle_contract') != 2 or sdd.get('provider') != 'bmad'
            or any(name != '_contract' for name in sdd.get('native_reviews', {}))
            or sdd.get('native_review_history') or sdd.get('native_loopback')):
        return False
    from scripts.cao_native_sync import native_sync_state
    observed = native_sync_state(repo, work)
    return observed.get('state') == 'observed' and observed.get('canonical') in {'ready', 'in_progress'}


def initial_implementation_action(repo, work, blocker):
    """No ticket means the provider still owns the Implement -> Review transition.

    A missing closing obligation alone is not evidence that implementation is
    finished. Explicit preparation starts review; never infer that from paths,
    test results, or the existence of a design document.
    """
    sdd = work.get('sdd') or {}
    if (blocker.get('obligation') != 'native_review'
            or blocker.get('reason') != 'NATIVE_REVIEW_REQUIRED'
            or not initial_implementation_pending(repo, work)):
        return None
    decision = sdd.get('route_decision') or {}
    contracts = decision.get('contracts') or {}
    contract = contracts.get('implementation' if decision.get('build_route') == 'dispatch' else 'review') or {}
    source = contract.get('path')
    location = f'`{source}`' if source else 'the installed native workflow and bound SPEC'
    return {'type': 'agent', 'stage': 'execution', 'native_phase': 'implementation',
            'reason': 'NATIVE_IMPLEMENTATION_CONTINUE', 'blocker': blocker,
            'instruction': f'Follow the Implement section of {location}: implement the bound SPEC and run native checks first. '
                'After implementation and native checks, follow its Review section and explicitly run '
                '`cao sdd review prepare` with the actual review instructions and current model. '
                'Preparing or binding a SPEC does not start code review. No review ticket has started; '
                'the independent review obligation remains required before verification and completion.'}
