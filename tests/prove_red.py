"""prove_red.py -- break the code under test one way at a time, in a scratch copy, and require the
named test to FAIL on its assertion; first, a control run of the whole suite on the unbroken copy
must pass. A test never seen red proves nothing (README.md, "Tests").

The tests for the site readiness fixes (busmaps 1c7e7e6) were also run against 10913c8, the commit
before them, and failed there; this script covers the tests whose code that commit did not change,
and every guard of the operator fixes (E-01, O-01, O-03, O-04, O-05) and of the places each bus
reaches (plan C19), one break each, and of plan item 14's site-review changes, item 15 and the alt text. The report
Worker's guards (worker/) are broken the same way; a test named "node:<title>" is the Worker test of
that title, run with Node's own runner (`node` must be on the PATH), and "node:CONTROL" is its control.
A break whose text no longer matches the code is reported, never skipped: update it with the code.

Run from any folder; there are no placeholders:

    python -I tests/prove_red.py

Exit 0 every break went red and the control passed, 1 otherwise.
"""
import os, re, shutil, subprocess, sys, tempfile
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(tempfile.mkdtemp(prefix="busmaps-prove-red-"), "copy")
BREAKS = [
  ("site/build_site.py", "import argparse", "import argparse", "CONTROL"),
  ("site/build_site.py", 'return host == "github.io" or host.endswith(".github.io")', 'return True',
   "test_build_site.BuildSite.test_busmaps_uk_only_404_is_noindex"),
  ("site/build_site.py", 'body = f"""<h1>About these maps</h1>', 'body = f"""<h1>About these maps</h1><!-- {dt.datetime.now().isoformat()} -->',
   "test_build_site.BuildSite.test_second_build_gives_identical_bytes"),
  ("site/build_site.py", "write(out, refused_page(t, auth, a.repo))", "pass",
   "test_build_site.BuildSite.test_builds_exit_zero_with_every_town_page"),
  # Review L-04, Cloudflare Web Analytics and the privacy page (4 December 2026).
  ("site/build_site.py", 'if not ANALYTICS:\n        return ""', 'if True:\n        return ""',
   "test_build_site.BuildSite.test_token_puts_the_beacon_on_every_page_once"),
  ("site/build_site.py", "    if ANALYTICS:\n        counting", "    if True:\n        counting",
   "test_build_site.BuildSite.test_no_token_no_beacon_and_privacy_says_nothing_is_counted"),
  ("site/build_site.py", ' <a href="{up}privacy/index.html">Privacy.</a></footer>', "</footer>",
   "test_build_site.BuildSite.test_every_page_links_the_privacy_page"),
  ("site/build_site.py", 'search = "" if temporary_host() else', 'search = "" if False else',
   "test_build_site.BuildSite.test_search_console_only_once_the_site_is_at_its_own_address"),
  ("site/build_site.py", "if a.analytics_token and not TOKEN.match(a.analytics_token):", "if False:",
   "test_build_site.BuildSite.test_a_malformed_token_is_refused"),
  # Plan item 11: the privacy page names the report Worker and Turnstile exactly when the buttons use them.
  ("site/build_site.py", "    if not REPORT:\n        return f", "    if True:\n        return f",
   "test_build_site.BuildSite.test_privacy_names_the_worker_and_turnstile_when_the_buttons_use_them"),
  ("site/build_site.py", '    if not REPORT:\n        return "This site', '    if True:\n        return "The maps',
   "test_build_site.BuildSite.test_privacy_says_github_and_no_turnstile_while_the_buttons_open_github"),
  ("site/build_site.py", "{reports_section(repo)}", "{reports_section(repo) if False else ''}",
   "test_build_site.BuildSite.test_privacy_says_github_and_no_turnstile_while_the_buttons_open_github"),
  ("pipeline/fingerprint.py", 'why.append("new")', "pass",
   "test_fingerprint.Fingerprint.test_first_run_builds_every_town"),
  ("pipeline/fingerprint.py", 'if prev.get("fingerprint") != now:', "if True:",
   "test_fingerprint.Fingerprint.test_unchanged_town_is_skipped"),
  ("pipeline/fingerprint.py", 'why.append("services")', "pass",
   "test_fingerprint.Fingerprint.test_changed_town_is_rebuilt_and_its_neighbour_is_not"),
  ("pipeline/fingerprint.py", 'if prev.get("builtEngine") != engine:', "if False:",
   "test_fingerprint.Fingerprint.test_new_engine_rebuilds_every_town"),
  ("pipeline/publish.py", '        if g["decision"] == "publish":\n            st["published"]', '        if False:\n            st["published"]',
   "test_publish.Publish.test_publish_moves_the_outcome_and_the_dated_line"),
  ("pipeline/publish.py", 'if g["decision"] != "hold":\n', "if True:\n",
   "test_publish.Publish.test_hold_keeps_the_published_sheets_and_opens_an_issue"),
  ("pipeline/publish.py", 'st.pop("published", None)\n        results[name] = rec', 'pass\n        results[name] = rec',
   "test_publish.Publish.test_none_takes_the_sheets_down"),
  ("pipeline/publish.py", "and name not in uploaded and name not in into):", "and False):",
   "test_publish.Publish.test_publish_not_uploaded_is_not_live"),
  # The operator's guards (site readiness review E-01, O-01, O-03, O-04, O-05; tests/test_operator.py)
  ('pipeline/upload_sheets.py', 'max_workers=a.workers', 'max_workers=1',
   'test_operator.Upload.test_towns_go_up_side_by_side'),
  ('pipeline/upload_sheets.py', 'if deadline is not None and time.monotonic() >= deadline:', 'if False:',
   'test_operator.Upload.test_the_deadline_defers_the_towns_not_started'),
  ('pipeline/upload_sheets.py', 'read back)")\n            record()', 'read back)")',
   'test_operator.Upload.test_the_record_is_written_town_by_town'),
  ('pipeline/publish.py', 'cut_short = upload.get("status") == "partial"', 'cut_short = False',
   'test_operator.OperatorPublish.test_partial_upload_is_red_and_keeps_what_went_up'),
  ('pipeline/publish.py', 'any(n not in deferred for n in not_live)', 'bool(not_live)',
   'test_operator.OperatorPublish.test_deferred_town_is_not_live_and_not_red'),
  ('.github/workflows/build.yml', '    timeout-minutes: 120', '    timeout-minutes: 30',
   'test_operator.Workflow.test_publish_has_room_and_always_folds'),
  ('.github/workflows/build.yml', '      - name: Fold the records into state/, and the issues\n        if: always()\n', '      - name: Fold the records into state/, and the issues\n',
   'test_operator.Workflow.test_publish_has_room_and_always_folds'),
  ('pipeline/plan_run.py', 'if actor not in allowed:', 'if False:',
   'test_operator.Release.test_only_a_releaser_may_release'),
  ('pipeline/plan_run.py', 'elif not LINK.search(why):', 'elif False:',
   'test_operator.Release.test_a_reason_without_a_link_is_refused'),
  ('pipeline/plan_run.py', 'elif town not in scope:', 'elif False:',
   'test_operator.Release.test_a_town_outside_the_scope_is_refused'),
  ('pipeline/plan_run.py', 'elif town in suppressed:', 'elif False:',
   'test_operator.Release.test_a_suppressed_town_cannot_be_released'),
  ('pipeline/release_args.py', 'set(releases) & here', 'set(releases)',
   'test_operator.Release.test_each_tile_gets_only_its_own_releases'),
  ('pipeline/fingerprint.py', 'why.append("released")', 'pass',
   'test_operator.ReleaseFingerprint.test_released_lifted_and_suppressed'),
  ('pipeline/publish.py', 'if g.get("released") and g["decision"] != "hold":\n            st["released"]', 'if False:\n            st["released"]',
   'test_operator.OperatorPublish.test_released_town_is_recorded_and_its_held_issue_closed'),
  ('.github/workflows/build.yml', '--register "$REG" "${R[@]}"', '--register "$REG"',
   'test_operator.Workflow.test_releases_reach_the_gate_from_peter_only'),
  ('pipeline/feed_check.py', 'over = {k: f for k, f in falls.items() if f > a.max_fall}', 'over = {}',
   'test_operator.FeedCheck.test_a_large_fall_stops_the_run'),
  ('pipeline/feed_check.py', '    if err:\n        print(f"::error::the bus feed is unusable', '    if False:\n        print(f"::error::the bus feed is unusable',
   'test_operator.FeedCheck.test_not_a_zip_stops_the_run'),
  ('pipeline/publish.py', 'mass = len(opens) > mass_hold_limit(len(records))', 'mass = False',
   'test_operator.OperatorPublish.test_mass_hold_opens_one_issue_and_is_red'),
  ('pipeline/publish.py', '"feedCounts": plan.get("feedCounts") or old_last.get("feedCounts"),', '"feedCounts": plan.get("feedCounts"),',
   'test_operator.OperatorPublish.test_feed_counts_become_the_baseline_or_are_kept'),
  ('.github/workflows/build.yml', 'python -I "$GITHUB_WORKSPACE/busmaps/pipeline/feed_check.py"', 'true "$GITHUB_WORKSPACE/busmaps/pipeline/feed_chek.py"',
   'test_operator.Workflow.test_the_feed_is_checked_before_building'),
  ('pipeline/record_failure.py', 'if last.get("run") == a.run_url:', 'if False:',
   'test_operator.RecordFailure.test_a_run_the_publish_job_committed_writes_nothing'),
  ('pipeline/record_failure.py', 'last["failed"] = {', 'last["_failed"] = {',
   'test_operator.RecordFailure.test_a_failed_prepare_leaves_a_commit_and_keeps_the_baseline'),
  ('.github/workflows/build.yml', 'if: always() && !inputs.site_only && !inputs.dry_run', 'if: !inputs.site_only && !inputs.dry_run',
   'test_operator.Workflow.test_every_run_on_main_leaves_a_commit'),
  ('pipeline/publish.py', '        published.pop(name, None)\n        if name in fps:', '        pass\n        if name in fps:',
   'test_operator.OperatorPublish.test_suppressed_town_loses_its_sheets'),
  ('pipeline/publish.py', 'st.pop("suppressed", None)   # a lifted', 'pass   # a lifted',
   'test_operator.OperatorPublish.test_lifted_town_drops_its_mark_once_rebuilt'),
  ('pipeline/fingerprint.py', '        if name in suppressed:\n            why = []', '        if False:\n            why = []',
   'test_operator.ReleaseFingerprint.test_released_lifted_and_suppressed'),
  ('pipeline/fingerprint.py', 'why.append("lifted")', 'pass',
   'test_operator.ReleaseFingerprint.test_released_lifted_and_suppressed'),
  ('pipeline/upload_sheets.py', 'err = withdraw(awscli, endpoint, a.bucket, slugs[name])', 'err = ""',
   'test_operator.Upload.test_a_suppressed_town_is_withdrawn_and_never_uploaded'),
  ('pipeline/upload_sheets.py', '    for n in held_back:\n        towns.pop(n)', '    for n in held_back:\n        pass',
   'test_operator.Upload.test_a_suppressed_town_is_withdrawn_and_never_uploaded'),
  ('pipeline/upload_sheets.py', '    if a.paused:\n', '    if False:\n',
   'test_operator.Upload.test_paused_uploads_nothing_but_still_withdraws'),
  ('site/build_site.py', '"drawn": o.get("kind") == "S5" and name not in suppressed,', '"drawn": o.get("kind") == "S5",',
   'test_operator.SuppressedPage.test_a_suppressed_town_shows_no_sheets'),
  # Near-copies (plan C10; tests/test_near_copies.py): the paper's five tests first, then the rest.
  ('pipeline/near_copies.py', 'return tiers + (-cands[n]["own"], -len(cands[n]["stops"]), n)', 'return tiers + (-len(cands[n]["stops"]), n)',
   'test_near_copies.TheFiveTests.test_nutfield_and_south_nutfield_merge_into_nutfield'),
  ('pipeline/near_copies.py', 'shutil.rmtree(d)', 'pass',
   'test_near_copies.TheFiveTests.test_nutfield_and_south_nutfield_merge_into_nutfield'),
  ('pipeline/publish.py', '            published.pop(name, None)\n            if v.get(', '            pass\n            if v.get(',
   'test_near_copies.TheFiveTests.test_nutfield_and_south_nutfield_merge_into_nutfield'),
  ('pipeline/near_copies.py', 'by_routes[c["routes"]].append(name)', 'by_routes[()].append(name)',
   'test_near_copies.TheFiveTests.test_one_route_more_on_one_side_does_not_merge'),
  ('pipeline/near_copies.py', 'if fewer and shared >= SHARE * fewer:', 'if fewer and shared > SHARE * fewer:',
   'test_near_copies.TheFiveTests.test_stow_and_sturton_merge_at_two_shared_stops_of_four'),
  ('pipeline/near_copies.py', 'SHARE = 0.5 ', 'SHARE = 0.25 ',
   'test_near_copies.TheFiveTests.test_stow_and_sturton_do_not_merge_at_one_shared_stop'),
  ('pipeline/near_copies.py', 'if decision in ("publish", "unchanged") and kind == "S5":', 'if decision in ("publish", "unchanged", "none"):',
   'test_near_copies.TheFiveTests.test_a_refused_place_leaves_its_neighbour_published_as_itself'),
  ('pipeline/near_copies.py', '.strip().lower() == "yes"}', '.strip().lower() == "no"}',
   'test_near_copies.TheRuleCarriedOut.test_a_hand_built_town_keeps_its_sheet_whatever_the_counts'),
  ('pipeline/near_copies.py', 'fresh = group(cands, edges, [set(named), built])', 'fresh = group(cands, edges, [set(), built])',
   'test_near_copies.TheRuleCarriedOut.test_a_person_names_the_keeper'),
  ('pipeline/near_copies.py', 'if cands[p]["live"]:\n            kept.add(p)', 'if True:\n            kept.add(p)',
   'test_near_copies.TheRuleCarriedOut.test_a_named_keeper_with_no_sheets_up_is_rebuilt_before_it_takes_over'),
  ('pipeline/near_copies.py', '    if not swapped:\n', '    if True:\n',
   'test_near_copies.TheRuleCarriedOut.test_a_keeper_change_is_held_for_a_person'),
  ('pipeline/publish.py', 'st["unmerged"] = plan["today"]      # fingerprint.py', 'pass      # fingerprint.py',
   'test_near_copies.TheRuleCarriedOut.test_a_town_that_leaves_its_group_is_rebuilt'),
  ('pipeline/fingerprint.py', 'why.append("unmerged")', 'pass',
   'test_near_copies.TheRuleCarriedOut.test_a_town_that_leaves_its_group_is_rebuilt'),
  ('pipeline/tile_record.py', 'REACH_KM = 1.2 ', 'REACH_KM = 1.4 ',
   'test_near_copies.ReachStops.test_pack_records_the_stops_within_reach_and_the_locality_count'),
  ('site/build_site.py', 'if k and k["drawn"] and t["name"] not in suppressed:', 'if False:',
   'test_near_copies.TownPage.test_a_merged_town_shows_its_keepers_sheets_and_the_keeper_names_it'),
  ('site/build_site.py', 'k.setdefault("serves", []).append(t)', 'pass',
   'test_near_copies.TownPage.test_a_merged_town_shows_its_keepers_sheets_and_the_keeper_names_it'),
  ('.github/workflows/build.yml', '(inputs.site_only || ((needs.publish.result', '(((needs.publish.result',
   'test_operator.Workflow.test_the_pause_and_the_site_only_dispatch'),
  # The report Worker's door (worker/README.md): the site's buttons, the run's cap, and the Worker's own guards.
  ('site/build_site.py', '    if REPORT:\n        q = {"town": name, **extra}', '    if False:\n        q = {"town": name, **extra}',
   'test_build_site.BuildSite.test_report_url_sends_every_button_to_the_worker'),
  ('site/build_site.py', '    if REPORT:\n        return ("The report button opens a short form.', '    if False:\n        return ("The report button opens a short form.',
   'test_build_site.BuildSite.test_report_url_sends_every_button_to_the_worker'),
  ('.github/workflows/build.yml', '--site-url "$SITE_URL" \\\n            --report-url "$REPORT_URL" --analytics-token', '--site-url "$SITE_URL" --analytics-token',
   'test_operator.Workflow.test_the_pages_are_told_the_report_worker'),
  ('pipeline/plan_run.py', 'if r["town"] not in taken and len(taken) < a.max_requests:', 'if r["town"] not in taken:',
   'test_operator.RequestCap.test_the_oldest_towns_are_taken_and_the_rest_deferred'),
  ('pipeline/fingerprint.py', 'if r.get("town") and not r.get("deferred")}', 'if r.get("town")}',
   'test_operator.ReleaseFingerprint.test_a_deferred_request_is_not_rebuilt'),
  ('worker/report.mjs', 'import', 'import', 'node:CONTROL'),
  ('worker/report.mjs', '  if (!token) return false;\n', '',
   'node:a POST without a bot-check token opens nothing and asks nobody'),
  ('worker/report.mjs', 'return j.success === true;', 'return true;',
   'node:a failed bot check opens nothing'),
  ('worker/report.mjs', 'const missing = REQUIRED.filter((k) => !env[k]);', 'const missing = [];',
   'node:unset, it says so and sends nothing anywhere'),
  ('worker/report.mjs', 'const town = towns.get(asked.trim().toLowerCase());', 'const town = towns.get(asked.trim().toLowerCase()) || { name: asked, page: "x" };',
   'node:a town not in towns.json is refused'),
  ('worker/report.mjs', '  if (already) {', '  if (false) {',
   'node:a second request for the same town opens nothing'),
  ('worker/report.mjs', '  if (open.length >= cap) {', '  if (false) {',
   'node:no more than MAX_OPEN_REBUILDS requests wait at once'),
  ('worker/report.mjs', '    if (got.length < 100) break;', '    break;',
   'node:the open requests are counted across pages'),
  ('worker/report.mjs', '  if (recent.length >= int(env.MAX_MISTAKES_PER_DAY, 20)) {', '  if (false) {',
   'node:no more than MAX_MISTAKES_PER_DAY reports in 24 hours'),
  ('worker/report.mjs', 'text.length < TEXT_MIN || ', '',
   'node:a mistake report needs a place and some words, and not too many'),
  ('worker/report.mjs', '"`".repeat(Math.max(3, run + 1))', '"```"',
   'node:a mistake report opens a labelled issue with the words fenced'),
  ('worker/report.mjs', '  if (!pkcs1) return der;\n', '  return der;\n',
   "node:the App's token is a valid RS256 JWT from a PKCS#1, as GitHub downloads it key"),
  # The places each bus reaches (plan C19; tests/test_tile_record.py, test_publish.py, test_build_site.py)
  ('pipeline/tile_record.py', 'if f"stop:{s}@{key}#{i}" not in unplaced]', ']',
   'test_tile_record.PlacesOf.test_spokes_in_order_with_their_badges_and_only_the_printed_names'),
  ('pipeline/tile_record.py', 'key = f"{route}#{seen[route]}" if count[route] > 1 else route', 'key = route',
   'test_tile_record.PlacesOf.test_spokes_in_order_with_their_badges_and_only_the_printed_names'),
  ('pipeline/tile_record.py', 'ext = [b for b in r["external"] if str(b.get("route")) not in hidden]', 'ext = r["external"]',
   'test_tile_record.PlacesOf.test_spokes_in_order_with_their_badges_and_only_the_printed_names'),
  ('pipeline/tile_record.py', 'for p in ticks + [str(b.get("label") or (stops[-1] if stops else ""))]:', 'for p in ticks + stops[-1:]:',
   'test_tile_record.PlacesOf.test_spokes_in_order_with_their_badges_and_only_the_printed_names'),
  ('pipeline/tile_record.py', 'rec["places"] = plc', 'pass',
   'test_tile_record.PlacesOf.test_pack_carries_the_places_in_the_record'),
  ('pipeline/publish.py', 'st["published"]["places"] = rec["places"]', 'pass',
   'test_publish.Publish.test_publish_moves_the_outcome_and_the_dated_line'),
  ('pipeline/publish.py', '            for k in ("services", "places"):\n', '            for k in ("services",):\n',
   'test_publish.Publish.test_unchanged_fills_in_missing_places_and_moves_nothing_else'),
  ('site/build_site.py', 'if p.strip().lower() == b.lower():\n                continue', 'if False:\n                continue',
   'test_build_site.BuildSite.test_places_you_can_reach_one_row_a_place_with_its_buses'),
  ('site/build_site.py', 'return order.index(r) if r in order else len(order)', 'return 0',
   'test_build_site.BuildSite.test_places_you_can_reach_one_row_a_place_with_its_buses'),
  ('site/build_site.py', '+ (" Every place it names is in the places table below." if reach else ""))', '+ "")',
   'test_build_site.BuildSite.test_places_you_can_reach_one_row_a_place_with_its_buses'),
  ('site/build_site.py', 'if str(route) in sp.get("routes", []):', 'if True:',
   'test_build_site.BuildSite.test_services_json_gives_each_service_its_places_in_order'),
  ('site/build_site.py', 'if places is not None else {}))', 'if True else {}))',
   'test_build_site.BuildSite.test_a_town_published_before_c19_claims_no_places'),
  # Plan item 14's site-review changes, item 15 and the alt text (tests/test_build_site.py SiteReview, CheckLinks)
  ('site/build_site.py', """f"Last updated on {long_date(st.get('checkedAt') or st.get('builtAt'))}.")""", """"Its maps will appear here once they draw cleanly.")""",
   'test_build_site.SiteReview.test_a_no_map_page_promises_nothing_and_leads_with_where_to_look'),
  ('site/build_site.py', 'if url in (LINKS.get("dead") or {}):', 'if False:',
   'test_build_site.SiteReview.test_a_dead_council_link_becomes_its_sites_home_page'),
  ('site/build_site.py', 'whats = out.setdefault(url, (who, []))[1]', 'whats = out.setdefault(url + "#" * len(out), (who, []))[1]',
   'test_build_site.SiteReview.test_one_link_where_the_directory_gives_one_page_twice'),
  ('site/build_site.py', '    if LINKS.get("checked"):\n        when +=', '    if False:\n        when +=',
   'test_build_site.SiteReview.test_the_directory_has_one_date_line_an_a_to_z_and_a_lookup'),
  ('site/build_site.py', 'letters.setdefault(lta[:1].upper(), anchor(lta))', 'letters[lta[:1].upper()] = anchor(lta)',
   'test_build_site.SiteReview.test_the_directory_has_one_date_line_an_a_to_z_and_a_lookup'),
  ('site/build_site.py', '{sample_html(sample_town(towns))}', '',
   'test_build_site.SiteReview.test_the_home_page_shows_one_real_sheet_and_counts_the_maps'),
  ('site/build_site.py', '.replace(/\\bsaint\\b/g,"st")', '',
   'test_build_site.SiteReview.test_the_search_ignores_apostrophes_and_reads_saint_as_st'),
  ('site/build_site.py', "[\\u0300-\\u036f'\\u2019]", '[\\u0300-\\u036f]',
   'test_build_site.SiteReview.test_the_search_ignores_apostrophes_and_reads_saint_as_st'),
  ('site/build_site.py', 'li.insertAdjacentHTML("beforeend",{json.dumps(NOT_LISTED.format(up=""))});', 'li.insertAdjacentHTML("beforeend","");',
   'test_build_site.SiteReview.test_a_town_not_found_states_the_rule_and_where_else_to_look'),
  ('site/build_site.py', 'return APOS_RE.sub(lambda m: APOS[m.group(0)], text)', 'return text',
   'test_build_site.SiteReview.test_a_town_name_from_the_feed_takes_its_apostrophe'),
  ('site/build_site.py', '</h1>\n{council_line(t, up)}\n<p class="warn">', '</h1>\n<p class="warn">',
   'test_build_site.SiteReview.test_the_breadcrumb_is_all_towns_then_the_town_and_the_council_is_a_line_below'),
  ('site/assets/site.css', '  figure.external { order: 2; margin-top: 26px; }', '  figure.external { order: 5; margin-top: 26px; }',
   'test_build_site.SiteReview.test_on_a_phone_both_maps_come_before_the_tables_and_the_header_row_is_kept'),
  ('site/assets/site.css', '  table.services thead { position: absolute;', '  table.services thead { display: none; position: absolute;',
   'test_build_site.SiteReview.test_on_a_phone_both_maps_come_before_the_tables_and_the_header_row_is_kept'),
  ('site/build_site.py', 'for s in sorted(svcs, key=route_key):', 'for s in svcs:',
   'test_build_site.SiteReview.test_the_services_table_is_sorted_says_not_times_and_links_each_operator'),
  ('site/build_site.py', 'return words + " (no Sunday)"', 'return words',
   'test_build_site.SiteReview.test_the_services_table_is_sorted_says_not_times_and_links_each_operator'),
  ('site/build_site.py', '{operator_html(s.get("operator"))}', '{E(s.get("operator") or "")}',
   'test_build_site.SiteReview.test_the_services_table_is_sorted_says_not_times_and_links_each_operator'),
  ('site/build_site.py', """named = f'<span class="vh">: {E(which)},</span>'""", 'named = ""',
   'test_build_site.SiteReview.test_download_is_the_button_report_is_a_link_and_each_link_names_its_map'),
  ('site/build_site.py', 'email_too = "" if REPORT else', 'email_too = "" if True else',
   'test_build_site.SiteReview.test_the_email_stands_beside_the_rebuild_button_until_the_worker_is_set'),
  ('site/build_site.py', 'The maps were last brought up to date on', 'The bus data was last checked on',
   'test_build_site.SiteReview.test_checked_means_a_person_and_about_starts_with_who'),
  ('site/build_site.py', '    if not drawn or st.get("decision") == "hold":\n        return ""', '    if not drawn:\n        return ""',
   'test_build_site.SiteReview.test_a_town_looked_at_again_says_so_under_the_warning'),
  ('site/build_site.py', '{again}\n{held}', '{held}',
   'test_build_site.SiteReview.test_a_town_looked_at_again_says_so_under_the_warning'),
  ('site/build_site.py', 'if seen > built else', 'if False else',
   'test_build_site.SiteReview.test_checked_again_tells_a_rebuild_from_a_skip'),
  ('site/build_site.py', '+ (" Every bus on it is in the bus services table below." if svcs else ""))', '+ " Every bus on it is in the bus services table below.")',
   'test_build_site.SiteReview.test_each_sheet_has_a_short_alt_that_points_to_its_table'),
  ('site/build_site.py', '    if b not in SHARED:\n        return b', '    if True:\n        return b',
   'test_build_site.SiteReview.test_a_shared_name_carries_its_district'),
  ('site/build_site.py', '<picture><source srcset="{up}assets/busmaps-logo-white.svg" media="(prefers-color-scheme: dark)">',
   '<img class="dark" src="{up}assets/busmaps-logo-white.svg" alt="BusMaps.uk"><picture><source srcset="{up}assets/busmaps-logo-white.svg" media="(prefers-color-scheme: dark)">',
   'test_build_site.SiteReview.test_one_logo_image_whatever_the_colour_scheme'),
  ('site/check_links.py', 'return "dead" if err.code in DEAD_CODES else None', 'return "dead"',
   'test_build_site.CheckLinks.test_only_404_410_and_no_such_host_are_dead'),
  ('site/check_links.py', 'return "dead"                       # the host no longer resolves', 'return None',
   'test_build_site.CheckLinks.test_only_404_410_and_no_such_host_are_dead'),
  ('site/check_links.py', '            if u and u not in out:', '            if u:',
   'test_build_site.CheckLinks.test_every_address_once'),
  ('site/check_links.py', 'if e.code not in (403, 405, 501) or method == "GET":', 'if True:',
   'test_build_site.CheckLinks.test_against_a_local_server'),
  # Plan item 9 (C17): the story page and the feedback period (9 December 2026).
  ('site/build_site.py', 'write(os.path.join(a.out, "about", "story", "index.html"), story_page(fb, fstate))', 'pass',
   'test_build_site.StoryPage.test_the_story_is_written_with_peters_four_facts_and_no_marker'),
  ('site/build_site.py', '<a href="story/index.html">a longer note', '<a href="#">a longer note',
   'test_build_site.StoryPage.test_about_links_the_story_and_the_sitemap_lists_it'),
  ('site/build_site.py', '("about/story/", None), ', '',
   'test_build_site.StoryPage.test_about_links_the_story_and_the_sitemap_lists_it'),
  ('site/build_site.py', 'if not (fb.get("formUrl") and', 'if not (True and',
   'test_build_site.StoryPage.test_while_there_is_no_form_nothing_asks_for_feedback'),
  ('site/build_site.py', 'or today < fb["opens"]:', 'or False:',
   'test_build_site.StoryPage.test_while_there_is_no_form_nothing_asks_for_feedback'),
  ('site/build_site.py', 'if town and fb.get("townField"):', 'if False:',
   'test_build_site.StoryPage.test_an_open_window_puts_the_panel_on_the_home_and_town_pages_with_the_town_filled_in'),
  ('site/build_site.py', 'return "open" if today <= fb["closes"] else "closed"', 'return "open"',
   'test_build_site.StoryPage.test_a_closed_window_takes_the_panels_off_and_keeps_what_you_told_us'),
  ('.github/workflows/build.yml', '        continue-on-error: true\n        timeout-minutes: 5\n', '        timeout-minutes: 5\n',
   'test_operator.Workflow.test_the_council_links_are_tested_and_a_failed_test_never_stops_the_pages'),
  ('.github/workflows/build.yml', ' "${LINKS[@]}"', '',
   'test_operator.Workflow.test_the_council_links_are_tested_and_a_failed_test_never_stops_the_pages'),
]
bad = 0
for f, old, new, test in BREAKS:
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    for d in ("site", "pipeline", "tests", ".github", "worker"):
        shutil.copytree(os.path.join(SRC, d), os.path.join(WORK, d), ignore=shutil.ignore_patterns("__pycache__"))
    p = os.path.join(WORK, f)
    text = open(p, encoding="utf-8").read()
    n = text.count(old)
    if n != 1 and test != "node:CONTROL":
        print(f"BREAK NOT APPLIED ({n} matches): {f}: {old!r}"); bad += 1; continue
    open(p, "w", encoding="utf-8", newline="\n").write(text.replace(old, new))
    if test.startswith("node:"):
        # The Worker's tests run under Node's own runner; TAP's closing counts say what ran.
        name = test[5:]
        pattern = [] if name == "CONTROL" else ["--test-name-pattern=^" + re.sub(r"[.*+?^${}()|[\]\\/]", lambda m: "\\" + m.group(0), name) + "$"]
        r = subprocess.run(["node", "--test", "--test-reporter=tap", *pattern, "worker/report.test.mjs"], cwd=WORK,
                           capture_output=True, text=True, encoding="utf-8")
        count = lambda k: int((re.search(rf"^# {k} (\d+)$", r.stdout, re.M) or [0, "0"])[1])
        if name == "CONTROL":
            ok = r.returncode == 0 and count("fail") == 0 and count("pass") > 0
            print(("NODE CONTROL GREEN (good)" if ok else "NODE CONTROL NOT GREEN (bad)") + f" pass {count('pass')}"); bad += 0 if ok else 1; continue
        verdict = "RED (good)" if r.returncode and count("fail") == 1 and count("pass") == 0 else "NOT A CLEAN RED (bad)"
        bad += 0 if verdict.startswith("RED") else 1
        print(f"{verdict:18} {name[:60]}  <- {f}: {old.strip()[:50]!r}")
        continue
    r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", *([] if test == "CONTROL" else ["-k", test.split(".")[-1]])], cwd=WORK,
                       capture_output=True, text=True)
    if test == "CONTROL":
        ok = r.returncode == 0 and r.stderr.rstrip().endswith("OK")
        print(("CONTROL GREEN (good)" if ok else "CONTROL NOT GREEN (bad)") + " " + r.stderr.strip().splitlines()[-1]); bad += 0 if ok else 1; continue
    ran = "Ran 1 test" in r.stderr
    verdict = "RED (good)" if r.returncode and ran and "FAILED (failures=1)" in r.stderr else "NOT A CLEAN RED (bad)"
    bad += 0 if verdict.startswith("RED") else 1
    last = [l for l in r.stderr.splitlines() if l.startswith(("AssertionError", "FAILED", "OK"))]
    print(f"{verdict:18} {test.split('.')[-1]}  <- {f}: {old.strip()[:50]!r}  | {last[0][:110] if last else ''}")
shutil.rmtree(os.path.dirname(WORK), ignore_errors=True)
print("all breaks went red" if not bad else f"{bad} PROBLEMS")
sys.exit(1 if bad else 0)
