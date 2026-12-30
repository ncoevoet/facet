// AUTO-GENERATED from i18n/translations/en.json by scripts/gen-i18n-keys.mjs.
// Do not edit by hand -- run `node scripts/gen-i18n-keys.mjs` to regenerate.
// Leaf values are the dot-path translation keys used by the `translate` pipe and I18nService.t().
// The interface is types only. The bundle carries TREE, which names each key once, and expands it on load.
//
// i18nKeys() returns the same table, for class-field initializers: always write
// `protected readonly I18N = i18nKeys();`, never `= I18N` or any other bare imported binding.
// Vitest's unit-test builder runs specs through Vite's SSR transform, which turns a class
// field whose initializer is a bare imported identifier into a `const X = ns.X` snapshot
// hoisted above the enclosing top-level statement. With the zone.js test polyfill the builder
// lowers async arrows to `__async(this, ...)`; that top-level `this` makes esbuild wrap the
// spec as CommonJS and initialize this module lazily inside `init_keys()`, so the snapshot
// is taken before the table exists and every template binding dereferences `undefined`.
// A call is rewritten to a live namespace access and runs at construction, after init.

export interface I18nKeys {
  readonly logical_assets: {
    readonly refresh_error: "logical_assets.refresh_error";
    readonly title: "logical_assets.title";
    readonly preserve: "logical_assets.preserve";
    readonly choose_files: "logical_assets.choose_files";
    readonly member_limit: "logical_assets.member_limit";
    readonly primary: "logical_assets.primary";
    readonly primary_missing: "logical_assets.primary_missing";
    readonly primary_for: "logical_assets.primary_for";
    readonly review_group: "logical_assets.review_group";
    readonly review_primary: "logical_assets.review_primary";
    readonly ungroup: "logical_assets.ungroup";
    readonly preview_ungroup: "logical_assets.preview_ungroup";
    readonly confirm_group: "logical_assets.confirm_group";
    readonly confirm_primary: "logical_assets.confirm_primary";
    readonly confirm_ungroup: "logical_assets.confirm_ungroup";
    readonly rating: "logical_assets.rating";
    readonly favorite: "logical_assets.favorite";
    readonly acknowledge: "logical_assets.acknowledge";
    readonly updated: "logical_assets.updated";
    readonly no_candidates: "logical_assets.no_candidates";
    readonly load_error: "logical_assets.load_error";
    readonly review_error: "logical_assets.review_error";
    readonly apply_error: "logical_assets.apply_error";
  };
  readonly photo_refresh: {
    readonly limit: "photo_refresh.limit";
    readonly reasons: {
      readonly unavailable: "photo_refresh.reasons.unavailable";
      readonly changed: "photo_refresh.reasons.changed";
      readonly busy: "photo_refresh.reasons.busy";
      readonly failed: "photo_refresh.reasons.failed";
    };
    readonly title: "photo_refresh.title";
    readonly description: "photo_refresh.description";
    readonly one: "photo_refresh.one";
    readonly many: "photo_refresh.many";
    readonly start: "photo_refresh.start";
    readonly completed: "photo_refresh.completed";
    readonly failed: "photo_refresh.failed";
  };
  readonly ui: {
    readonly title: "ui.title";
    readonly filters: {
      readonly type: "ui.filters.type";
      readonly person: "ui.filters.person";
      readonly tag: "ui.filters.tag";
      readonly search: "ui.filters.search";
      readonly all: "ui.filters.all";
      readonly all_people: "ui.filters.all_people";
      readonly all_cameras: "ui.filters.all_cameras";
      readonly all_lenses: "ui.filters.all_lenses";
      readonly all_patterns: "ui.filters.all_patterns";
      readonly filename_placeholder: "ui.filters.filename_placeholder";
    };
    readonly toggles: {
      readonly hide_blinks: "ui.toggles.hide_blinks";
      readonly best_of_burst: "ui.toggles.best_of_burst";
      readonly hide_duplicates: "ui.toggles.hide_duplicates";
      readonly hide_details: "ui.toggles.hide_details";
    };
    readonly buttons: {
      readonly filters: "ui.buttons.filters";
      readonly compare: "ui.buttons.compare";
      readonly manage: "ui.buttons.manage";
      readonly apply: "ui.buttons.apply";
      readonly reset_all: "ui.buttons.reset_all";
      readonly clear: "ui.buttons.clear";
      readonly clear_all: "ui.buttons.clear_all";
      readonly copy: "ui.buttons.copy";
      readonly share: "ui.buttons.share";
      readonly view: "ui.buttons.view";
      readonly rename: "ui.buttons.rename";
      readonly delete: "ui.buttons.delete";
      readonly remove: "ui.buttons.remove";
      readonly dismiss: "ui.buttons.dismiss";
      readonly merge: "ui.buttons.merge";
      readonly back: "ui.buttons.back";
      readonly cancel: "ui.buttons.cancel";
      readonly download: "ui.buttons.download";
      readonly save: "ui.buttons.save";
      readonly saving: "ui.buttons.saving";
      readonly load_more: "ui.buttons.load_more";
    };
    readonly sort: {
      readonly date: "ui.sort.date";
    };
    readonly labels: {
      readonly photos: "ui.labels.photos";
      readonly photo_count: "ui.labels.photo_count";
      readonly photo: "ui.labels.photo";
      readonly selected: "ui.labels.selected";
      readonly of: "ui.labels.of";
      readonly from: "ui.labels.from";
      readonly to: "ui.labels.to";
      readonly loading: "ui.labels.loading";
      readonly na: "ui.labels.na";
    };
    readonly badges: {
      readonly best: "ui.badges.best";
      readonly best_of_burst: "ui.badges.best_of_burst";
      readonly best_of_bracket: "ui.badges.best_of_bracket";
      readonly best_of_panorama: "ui.badges.best_of_panorama";
      readonly best_of_hdr_panorama: "ui.badges.best_of_hdr_panorama";
      readonly best_of_duplicate: "ui.badges.best_of_duplicate";
      readonly blink: "ui.badges.blink";
      readonly bw: "ui.badges.bw";
      readonly dup: "ui.badges.dup";
      readonly rejected: "ui.badges.rejected";
    };
    readonly switch_language: "ui.switch_language";
    readonly theme: "ui.theme";
    readonly dark_mode: "ui.dark_mode";
    readonly light_mode: "ui.light_mode";
    readonly version: "ui.version";
    readonly display_menu: "ui.display_menu";
    readonly jobs_diagnostics: "ui.jobs_diagnostics";
    readonly copy_failed: "ui.copy_failed";
  };
  readonly dialog: {
    readonly cancel: "dialog.cancel";
    readonly confirm: "dialog.confirm";
    readonly close: "dialog.close";
    readonly connect_assistant: {
      readonly title: "dialog.connect_assistant.title";
      readonly menu: "dialog.connect_assistant.menu";
      readonly intro: "dialog.connect_assistant.intro";
      readonly no_tokens: "dialog.connect_assistant.no_tokens";
      readonly col_created: "dialog.connect_assistant.col_created";
      readonly col_last_used: "dialog.connect_assistant.col_last_used";
      readonly never_used: "dialog.connect_assistant.never_used";
      readonly revoke: "dialog.connect_assistant.revoke";
      readonly revoke_confirm: "dialog.connect_assistant.revoke_confirm";
      readonly revoke_confirm_yes: "dialog.connect_assistant.revoke_confirm_yes";
      readonly revoked: "dialog.connect_assistant.revoked";
      readonly load_failed: "dialog.connect_assistant.load_failed";
      readonly name_label: "dialog.connect_assistant.name_label";
      readonly name_placeholder: "dialog.connect_assistant.name_placeholder";
      readonly level_label: "dialog.connect_assistant.level_label";
      readonly level_readonly: "dialog.connect_assistant.level_readonly";
      readonly level_user: "dialog.connect_assistant.level_user";
      readonly level_edition: "dialog.connect_assistant.level_edition";
      readonly level_edition_badge: "dialog.connect_assistant.level_edition_badge";
      readonly mint: "dialog.connect_assistant.mint";
      readonly mint_failed: "dialog.connect_assistant.mint_failed";
      readonly revoke_failed: "dialog.connect_assistant.revoke_failed";
      readonly mint_limit: "dialog.connect_assistant.mint_limit";
      readonly open_install_remote: "dialog.connect_assistant.open_install_remote";
      readonly open_install_locked: "dialog.connect_assistant.open_install_locked";
      readonly unlock_for_full_editing: "dialog.connect_assistant.unlock_for_full_editing";
      readonly copied: "dialog.connect_assistant.copied";
      readonly revoke_aria: "dialog.connect_assistant.revoke_aria";
      readonly revoke_confirm_yes_aria: "dialog.connect_assistant.revoke_confirm_yes_aria";
      readonly cancel_revoke_aria: "dialog.connect_assistant.cancel_revoke_aria";
      readonly token_created_announce: "dialog.connect_assistant.token_created_announce";
      readonly manage_tokens: "dialog.connect_assistant.manage_tokens";
      readonly tab_connected: "dialog.connect_assistant.tab_connected";
      readonly tab_not_connected: "dialog.connect_assistant.tab_not_connected";
      readonly prompt_heading: "dialog.connect_assistant.prompt_heading";
      readonly prompt_warning: "dialog.connect_assistant.prompt_warning";
      readonly prompt_box_aria: "dialog.connect_assistant.prompt_box_aria";
      readonly copy_prompt: "dialog.connect_assistant.copy_prompt";
      readonly done: "dialog.connect_assistant.done";
      readonly prompt_intro: "dialog.connect_assistant.prompt_intro";
      readonly prompt_label_server: "dialog.connect_assistant.prompt_label_server";
      readonly prompt_label_url: "dialog.connect_assistant.prompt_label_url";
      readonly prompt_label_transport: "dialog.connect_assistant.prompt_label_transport";
      readonly prompt_label_header: "dialog.connect_assistant.prompt_label_header";
      readonly prompt_label_access: "dialog.connect_assistant.prompt_label_access";
      readonly prompt_token_rules: "dialog.connect_assistant.prompt_token_rules";
      readonly prompt_verify: "dialog.connect_assistant.prompt_verify";
      readonly prompt_capabilities: "dialog.connect_assistant.prompt_capabilities";
      readonly inpage_toggle: "dialog.connect_assistant.inpage_toggle";
      readonly inpage_hint: "dialog.connect_assistant.inpage_hint";
      readonly inpage_insecure: "dialog.connect_assistant.inpage_insecure";
      readonly inpage_changed: "dialog.connect_assistant.inpage_changed";
      readonly inpage_changed_plural: "dialog.connect_assistant.inpage_changed_plural";
    };
    readonly ok: "dialog.ok";
  };
  readonly pagination: {
    readonly scroll_for_more: "pagination.scroll_for_more";
    readonly end_of_results: "pagination.end_of_results";
  };
  readonly tooltip: {
    readonly not_computed: "tooltip.not_computed";
    readonly category: "tooltip.category";
    readonly aesthetic: "tooltip.aesthetic";
    readonly quality_score: "tooltip.quality_score";
    readonly face_quality: "tooltip.face_quality";
    readonly face_sharpness: "tooltip.face_sharpness";
    readonly eye_sharpness: "tooltip.eye_sharpness";
    readonly tech_sharpness: "tooltip.tech_sharpness";
    readonly composition: "tooltip.composition";
    readonly pattern: "tooltip.pattern";
    readonly power_points: "tooltip.power_points";
    readonly leading_lines: "tooltip.leading_lines";
    readonly exposure: "tooltip.exposure";
    readonly color: "tooltip.color";
    readonly contrast: "tooltip.contrast";
    readonly dynamic_range: "tooltip.dynamic_range";
    readonly saturation: "tooltip.saturation";
    readonly luminance: "tooltip.luminance";
    readonly noise: "tooltip.noise";
    readonly bonus_section: "tooltip.bonus_section";
    readonly isolation: "tooltip.isolation";
    readonly camera: "tooltip.camera";
    readonly lens: "tooltip.lens";
    readonly focal: "tooltip.focal";
    readonly aperture: "tooltip.aperture";
    readonly shutter: "tooltip.shutter";
    readonly iso: "tooltip.iso";
    readonly faces: "tooltip.faces";
    readonly face_ratio: "tooltip.face_ratio";
    readonly face_confidence: "tooltip.face_confidence";
    readonly face_sharp: "tooltip.face_sharp";
    readonly blink: "tooltip.blink";
    readonly rule_of_thirds: "tooltip.rule_of_thirds";
    readonly lines: "tooltip.lines";
    readonly top_picks: "tooltip.top_picks";
    readonly monochrome: "tooltip.monochrome";
    readonly silhouette_label: "tooltip.silhouette_label";
    readonly topiq_score: "tooltip.topiq_score";
    readonly histogram_spread: "tooltip.histogram_spread";
    readonly star_rating: "tooltip.star_rating";
    readonly aesthetic_iaa: "tooltip.aesthetic_iaa";
    readonly face_quality_iqa: "tooltip.face_quality_iqa";
    readonly liqe_score: "tooltip.liqe_score";
    readonly qrealign_score: "tooltip.qrealign_score";
    readonly aesthetic_v25: "tooltip.aesthetic_v25";
    readonly deqa_score: "tooltip.deqa_score";
    readonly subject_sharpness: "tooltip.subject_sharpness";
    readonly subject_prominence: "tooltip.subject_prominence";
    readonly subject_placement: "tooltip.subject_placement";
    readonly bg_separation: "tooltip.bg_separation";
    readonly form_section: "tooltip.form_section";
    readonly form_symmetry: "tooltip.form_symmetry";
    readonly form_balance: "tooltip.form_balance";
    readonly form_edge_entropy: "tooltip.form_edge_entropy";
    readonly form_fractal: "tooltip.form_fractal";
    readonly color_harmony: "tooltip.color_harmony";
    readonly caption: "tooltip.caption";
    readonly filter_by_person: "tooltip.filter_by_person";
    readonly histogram: "tooltip.histogram";
    readonly focal_35mm: "tooltip.focal_35mm";
    readonly exposure_compensation: "tooltip.exposure_compensation";
    readonly flash: "tooltip.flash";
    readonly flash_fired: "tooltip.flash_fired";
    readonly flash_off: "tooltip.flash_off";
    readonly white_balance: "tooltip.white_balance";
    readonly white_balance_auto: "tooltip.white_balance_auto";
    readonly white_balance_manual: "tooltip.white_balance_manual";
    readonly metering: "tooltip.metering";
    readonly metering_unknown: "tooltip.metering_unknown";
    readonly metering_average: "tooltip.metering_average";
    readonly metering_center_weighted: "tooltip.metering_center_weighted";
    readonly metering_spot: "tooltip.metering_spot";
    readonly metering_multi_spot: "tooltip.metering_multi_spot";
    readonly metering_pattern: "tooltip.metering_pattern";
    readonly metering_partial: "tooltip.metering_partial";
    readonly metering_other: "tooltip.metering_other";
    readonly dimensions: "tooltip.dimensions";
    readonly file_size: "tooltip.file_size";
    readonly folder: "tooltip.folder";
    readonly copy_folder: "tooltip.copy_folder";
    readonly artist: "tooltip.artist";
    readonly copyright: "tooltip.copyright";
    readonly raw_companion: "tooltip.raw_companion";
  };
  readonly photoCard: {
    readonly embed_to_file: "photoCard.embed_to_file";
    readonly duplicate_set: "photoCard.duplicate_set";
    readonly burst_set: "photoCard.burst_set";
    readonly sequence_set: "photoCard.sequence_set";
    readonly stack_set: "photoCard.stack_set";
    readonly open_detail: "photoCard.open_detail";
    readonly key_hint: "photoCard.key_hint";
  };
  readonly notifications: {
    readonly copied: "notifications.copied";
    readonly copied_count: "notifications.copied_count";
    readonly copied_count_plural: "notifications.copied_count_plural";
    readonly link_copied: "notifications.link_copied";
    readonly copy_failed: "notifications.copy_failed";
    readonly folder_copied: "notifications.folder_copied";
    readonly folder_copy_failed: "notifications.folder_copy_failed";
    readonly person_renamed: "notifications.person_renamed";
    readonly failed_rename: "notifications.failed_rename";
    readonly error_merging: "notifications.error_merging";
    readonly error_deleting: "notifications.error_deleting";
    readonly faces_assigned: "notifications.faces_assigned";
    readonly metadata_embedded: "notifications.metadata_embedded";
    readonly metadata_unchanged: "notifications.metadata_unchanged";
    readonly metadata_sidecar_only: "notifications.metadata_sidecar_only";
    readonly metadata_embed_failed: "notifications.metadata_embed_failed";
    readonly connection_error: "notifications.connection_error";
    readonly downloading_count: "notifications.downloading_count";
    readonly downloading_count_plural: "notifications.downloading_count_plural";
    readonly downloaded_count: "notifications.downloaded_count";
    readonly downloaded_count_plural: "notifications.downloaded_count_plural";
  };
  readonly manage_persons: {
    readonly title: "manage_persons.title";
    readonly instructions: "manage_persons.instructions";
    readonly no_selection: "manage_persons.no_selection";
    readonly select_second: "manage_persons.select_second";
    readonly ready_to_merge: "manage_persons.ready_to_merge";
    readonly source_label: "manage_persons.source_label";
    readonly target_label: "manage_persons.target_label";
    readonly confirm_merge: "manage_persons.confirm_merge";
    readonly confirm_delete: "manage_persons.confirm_delete";
    readonly select_target: "manage_persons.select_target";
    readonly merge_explanation: "manage_persons.merge_explanation";
    readonly sort: {
      readonly count_desc: "manage_persons.sort.count_desc";
      readonly count_asc: "manage_persons.sort.count_asc";
      readonly quality_asc: "manage_persons.sort.quality_asc";
      readonly quality_desc: "manage_persons.sort.quality_desc";
    };
    readonly change_avatar: "manage_persons.change_avatar";
    readonly select_avatar: "manage_persons.select_avatar";
    readonly enter_new_name: "manage_persons.enter_new_name";
    readonly assign_face: "manage_persons.assign_face";
    readonly select_face: "manage_persons.select_face";
    readonly select_person: "manage_persons.select_person";
    readonly search_persons: "manage_persons.search_persons";
    readonly error_loading_persons: "manage_persons.error_loading_persons";
    readonly suggest_merges: "manage_persons.suggest_merges";
    readonly person_fallback: "manage_persons.person_fallback";
    readonly photos_count: "manage_persons.photos_count";
    readonly unassigned: "manage_persons.unassigned";
    readonly face_number: "manage_persons.face_number";
    readonly loading: "manage_persons.loading";
    readonly no_faces_in_photo: "manage_persons.no_faces_in_photo";
    readonly error_loading_faces: "manage_persons.error_loading_faces";
    readonly error_self_merge: "manage_persons.error_self_merge";
    readonly error_avatar: "manage_persons.error_avatar";
    readonly error_assigning_faces: "manage_persons.error_assigning_faces";
    readonly rename_person: "manage_persons.rename_person";
    readonly confirm_remove_person: "manage_persons.confirm_remove_person";
    readonly remove_person_title: "manage_persons.remove_person_title";
    readonly new_person: "manage_persons.new_person";
    readonly needs_naming: "manage_persons.needs_naming";
    readonly needs_naming_help: "manage_persons.needs_naming_help";
    readonly new_person_dialog: {
      readonly title: "manage_persons.new_person_dialog.title";
      readonly name_placeholder: "manage_persons.new_person_dialog.name_placeholder";
      readonly save: "manage_persons.new_person_dialog.save";
    };
    readonly named: "manage_persons.named";
    readonly needs_naming_empty: "manage_persons.needs_naming_empty";
  };
  readonly compare: {
    readonly help: "compare.help";
    readonly title: "compare.title";
    readonly header: "compare.header";
    readonly comparisons: "compare.comparisons";
    readonly category: "compare.category";
    readonly strategy: "compare.strategy";
    readonly strategies: {
      readonly learning: "compare.strategies.learning";
      readonly uncertainty: "compare.strategies.uncertainty";
      readonly boundary: "compare.strategies.boundary";
      readonly active: "compare.strategies.active";
      readonly random: "compare.strategies.random";
    };
    readonly strategy_help: {
      readonly title: "compare.strategy_help.title";
      readonly learning_title: "compare.strategy_help.learning_title";
      readonly learning_desc: "compare.strategy_help.learning_desc";
      readonly uncertainty_title: "compare.strategy_help.uncertainty_title";
      readonly uncertainty_desc: "compare.strategy_help.uncertainty_desc";
      readonly boundary_title: "compare.strategy_help.boundary_title";
      readonly boundary_desc: "compare.strategy_help.boundary_desc";
      readonly active_title: "compare.strategy_help.active_title";
      readonly active_desc: "compare.strategy_help.active_desc";
      readonly random_title: "compare.strategy_help.random_title";
      readonly random_desc: "compare.strategy_help.random_desc";
    };
    readonly keyboard: {
      readonly hint: "compare.keyboard.hint";
      readonly left_wins: "compare.keyboard.left_wins";
      readonly right_wins: "compare.keyboard.right_wins";
      readonly equal: "compare.keyboard.equal";
      readonly skip: "compare.keyboard.skip";
    };
    readonly photo_a: "compare.photo_a";
    readonly photo_b: "compare.photo_b";
    readonly loading: "compare.loading";
    readonly no_photos: "compare.no_photos";
    readonly change_category: "compare.change_category";
    readonly score_prefix: "compare.score_prefix";
    readonly failed_to_load: "compare.failed_to_load";
    readonly actions: {
      readonly equal_quality: "compare.actions.equal_quality";
      readonly cant_compare: "compare.actions.cant_compare";
      readonly suggest_weights: "compare.actions.suggest_weights";
      readonly apply_config: "compare.actions.apply_config";
      readonly recalculate: "compare.actions.recalculate";
      readonly reset_weights: "compare.actions.reset_weights";
      readonly reset_all: "compare.actions.reset_all";
      readonly recalculating: "compare.actions.recalculating";
      readonly saving: "compare.actions.saving";
      readonly loading: "compare.actions.loading";
    };
    readonly tooltips: {
      readonly equal_quality: "compare.tooltips.equal_quality";
      readonly cant_compare: "compare.tooltips.cant_compare";
      readonly suggest_weights: "compare.tooltips.suggest_weights";
      readonly suggest_weights_disabled: "compare.tooltips.suggest_weights_disabled";
      readonly apply_config: "compare.tooltips.apply_config";
      readonly recalculate: "compare.tooltips.recalculate";
      readonly reset_weights: "compare.tooltips.reset_weights";
      readonly reset_all: "compare.tooltips.reset_all";
      readonly strategy_info: "compare.tooltips.strategy_info";
      readonly how_it_works: "compare.tooltips.how_it_works";
    };
    readonly stats: {
      readonly title: "compare.stats.title";
      readonly total: "compare.stats.total";
      readonly a_label: "compare.stats.a_label";
      readonly b_label: "compare.stats.b_label";
      readonly ties: "compare.stats.ties";
      readonly total_comparisons: "compare.stats.total_comparisons";
      readonly a_wins: "compare.stats.a_wins";
      readonly b_wins: "compare.stats.b_wins";
      readonly ties_label: "compare.stats.ties_label";
    };
    readonly weights: {
      readonly title: "compare.weights.title";
      readonly score_preview: "compare.weights.score_preview";
      readonly category_label: "compare.weights.category_label";
      readonly property: "compare.weights.property";
      readonly col_a: "compare.weights.col_a";
      readonly col_b: "compare.weights.col_b";
      readonly col_weight: "compare.weights.col_weight";
      readonly col_pct: "compare.weights.col_pct";
      readonly no_significant_changes: "compare.weights.no_significant_changes";
      readonly weight_changes: "compare.weights.weight_changes";
      readonly learned_from: "compare.weights.learned_from";
      readonly incl_ties: "compare.weights.incl_ties";
      readonly prediction_accuracy: "compare.weights.prediction_accuracy";
      readonly mispredicted: "compare.weights.mispredicted";
      readonly already_good: "compare.weights.already_good";
      readonly groups: {
        readonly quality: "compare.weights.groups.quality";
        readonly composition: "compare.weights.groups.composition";
        readonly technical: "compare.weights.groups.technical";
        readonly bonus: "compare.weights.groups.bonus";
      };
      readonly labels: {
        readonly aesthetic: "compare.weights.labels.aesthetic";
        readonly quality_score: "compare.weights.labels.quality_score";
        readonly face_quality: "compare.weights.labels.face_quality";
        readonly face_sharpness: "compare.weights.labels.face_sharpness";
        readonly eye_sharpness: "compare.weights.labels.eye_sharpness";
        readonly tech_sharpness: "compare.weights.labels.tech_sharpness";
        readonly composition: "compare.weights.labels.composition";
        readonly power_points: "compare.weights.labels.power_points";
        readonly leading_lines: "compare.weights.labels.leading_lines";
        readonly exposure: "compare.weights.labels.exposure";
        readonly color: "compare.weights.labels.color";
        readonly contrast: "compare.weights.labels.contrast";
        readonly dynamic_range: "compare.weights.labels.dynamic_range";
        readonly saturation: "compare.weights.labels.saturation";
        readonly noise_inv: "compare.weights.labels.noise_inv";
        readonly isolation: "compare.weights.labels.isolation";
      };
      readonly help: {
        readonly title: "compare.weights.help.title";
        readonly step1_title: "compare.weights.help.step1_title";
        readonly step1_desc: "compare.weights.help.step1_desc";
        readonly step2_title: "compare.weights.help.step2_title";
        readonly step2_desc: "compare.weights.help.step2_desc";
        readonly step3_title: "compare.weights.help.step3_title";
        readonly step3_positive: "compare.weights.help.step3_positive";
        readonly step3_zero: "compare.weights.help.step3_zero";
        readonly step3_negative: "compare.weights.help.step3_negative";
        readonly step4_title: "compare.weights.help.step4_title";
        readonly step4_desc: "compare.weights.help.step4_desc";
        readonly tip: "compare.weights.help.tip";
      };
    };
    readonly modal: {
      readonly title: "compare.modal.title";
      readonly photo: "compare.modal.photo";
      readonly current: "compare.modal.current";
      readonly select_category: "compare.modal.select_category";
      readonly analyze: "compare.modal.analyze";
      readonly apply_override: "compare.modal.apply_override";
      readonly no_conflicts: "compare.modal.no_conflicts";
      readonly filter_conflicts: "compare.modal.filter_conflicts";
      readonly suggested_changes: "compare.modal.suggested_changes";
      readonly photo_values: "compare.modal.photo_values";
      readonly cancel: "compare.modal.cancel";
    };
    readonly confirm: {
      readonly reset_title: "compare.confirm.reset_title";
      readonly reset_body: "compare.confirm.reset_body";
      readonly recalculate_title: "compare.confirm.recalculate_title";
      readonly recalculate_body: "compare.confirm.recalculate_body";
      readonly apply_title: "compare.confirm.apply_title";
      readonly apply_body: "compare.confirm.apply_body";
      readonly confirm_button: "compare.confirm.confirm_button";
      readonly cancel_button: "compare.confirm.cancel_button";
    };
    readonly notify: {
      readonly data_reset: "compare.notify.data_reset";
      readonly recalculate_complete: "compare.notify.recalculate_complete";
      readonly weights_saved: "compare.notify.weights_saved";
      readonly category_changed: "compare.notify.category_changed";
    };
    readonly error: {
      readonly load_pair: "compare.error.load_pair";
      readonly reset_failed: "compare.error.reset_failed";
      readonly recalculate_failed: "compare.error.recalculate_failed";
      readonly select_category_first: "compare.error.select_category_first";
      readonly no_weight_changes: "compare.error.no_weight_changes";
      readonly save_weights_failed: "compare.error.save_weights_failed";
      readonly no_suggestions: "compare.error.no_suggestions";
      readonly suggestions_failed: "compare.error.suggestions_failed";
      readonly category_change_failed: "compare.error.category_change_failed";
      readonly override_failed: "compare.error.override_failed";
      readonly analyze_failed: "compare.error.analyze_failed";
    };
  };
  readonly person_page: {
    readonly title: "person_page.title";
  };
  readonly sort_groups: {
    readonly general: "sort_groups.general";
    readonly face_metrics: "sort_groups.face_metrics";
    readonly technical: "sort_groups.technical";
    readonly color: "sort_groups.color";
    readonly exposure: "sort_groups.exposure";
    readonly composition: "sort_groups.composition";
    readonly subject_saliency: "sort_groups.subject_saliency";
    readonly content: "sort_groups.content";
    readonly camera: "sort_groups.camera";
  };
  readonly sort_options: {
    readonly aggregate: "sort_options.aggregate";
    readonly aesthetic: "sort_options.aesthetic";
    readonly qrealign_score: "sort_options.qrealign_score";
    readonly date_taken: "sort_options.date_taken";
    readonly date_added: "sort_options.date_added";
    readonly date_added_library: "sort_options.date_added_library";
    readonly star_rating: "sort_options.star_rating";
    readonly face_quality: "sort_options.face_quality";
    readonly eye_sharpness: "sort_options.eye_sharpness";
    readonly face_sharpness: "sort_options.face_sharpness";
    readonly face_ratio: "sort_options.face_ratio";
    readonly face_count: "sort_options.face_count";
    readonly tech_sharpness: "sort_options.tech_sharpness";
    readonly contrast_score: "sort_options.contrast_score";
    readonly noise_sigma: "sort_options.noise_sigma";
    readonly color_score: "sort_options.color_score";
    readonly mean_saturation: "sort_options.mean_saturation";
    readonly exposure_score: "sort_options.exposure_score";
    readonly mean_luminance: "sort_options.mean_luminance";
    readonly histogram_spread: "sort_options.histogram_spread";
    readonly dynamic_range_stops: "sort_options.dynamic_range_stops";
    readonly comp_score: "sort_options.comp_score";
    readonly power_point_score: "sort_options.power_point_score";
    readonly leading_lines_score: "sort_options.leading_lines_score";
    readonly isolation_bonus: "sort_options.isolation_bonus";
    readonly f_stop: "sort_options.f_stop";
    readonly focal_length: "sort_options.focal_length";
    readonly shutter_speed: "sort_options.shutter_speed";
    readonly topiq_score: "sort_options.topiq_score";
    readonly quality_score: "sort_options.quality_score";
    readonly deqa_score: "sort_options.deqa_score";
    readonly aesthetic_iaa: "sort_options.aesthetic_iaa";
    readonly aesthetic_v25: "sort_options.aesthetic_v25";
    readonly liqe_score: "sort_options.liqe_score";
    readonly face_quality_iqa: "sort_options.face_quality_iqa";
    readonly composition_pattern: "sort_options.composition_pattern";
    readonly subject_sharpness: "sort_options.subject_sharpness";
    readonly subject_prominence: "sort_options.subject_prominence";
    readonly subject_placement: "sort_options.subject_placement";
    readonly bg_separation: "sort_options.bg_separation";
    readonly face_confidence: "sort_options.face_confidence";
    readonly is_favorite: "sort_options.is_favorite";
    readonly is_rejected: "sort_options.is_rejected";
    readonly narrative_moment_confidence: "sort_options.narrative_moment_confidence";
  };
  readonly photo_types: {
    readonly all: "photo_types.all";
    readonly top_picks: "photo_types.top_picks";
    readonly portraits: "photo_types.portraits";
    readonly people: "photo_types.people";
    readonly landscapes: "photo_types.landscapes";
    readonly architecture: "photo_types.architecture";
    readonly nature: "photo_types.nature";
    readonly animals: "photo_types.animals";
    readonly art: "photo_types.art";
    readonly bw: "photo_types.bw";
    readonly low_light: "photo_types.low_light";
    readonly silhouettes: "photo_types.silhouettes";
    readonly macro: "photo_types.macro";
    readonly astro: "photo_types.astro";
    readonly street: "photo_types.street";
    readonly long_exposure: "photo_types.long_exposure";
    readonly aerial: "photo_types.aerial";
    readonly concert: "photo_types.concert";
  };
  readonly filter_labels: {
    readonly quality: "filter_labels.quality";
    readonly type: "filter_labels.type";
    readonly camera: "filter_labels.camera";
    readonly lens: "filter_labels.lens";
    readonly search: "filter_labels.search";
    readonly tag: "filter_labels.tag";
    readonly person: "filter_labels.person";
    readonly min_score: "filter_labels.min_score";
    readonly max_score: "filter_labels.max_score";
    readonly composition_pattern: "filter_labels.composition_pattern";
  };
  readonly errors: {
    readonly person_not_found: "errors.person_not_found";
    readonly photo_not_found: "errors.photo_not_found";
    readonly thumbnail_not_found: "errors.thumbnail_not_found";
    readonly database_error: "errors.database_error";
    readonly rate_limited: "errors.rate_limited";
    readonly access_denied: "errors.access_denied";
    readonly edition_expired: "errors.edition_expired";
    readonly server_error: "errors.server_error";
    readonly action_load_failed: "errors.action_load_failed";
    readonly action_failed: "errors.action_failed";
    readonly library_busy: "errors.library_busy";
    readonly server_detail: "errors.server_detail";
  };
  readonly language: {
    readonly en: "language.en";
    readonly fr: "language.fr";
    readonly de: "language.de";
    readonly it: "language.it";
    readonly es: "language.es";
  };
  readonly rating: {
    readonly stars: "rating.stars";
    readonly favorite: "rating.favorite";
    readonly rejected: "rating.rejected";
    readonly min_rating: "rating.min_rating";
    readonly favorites_only: "rating.favorites_only";
    readonly hide_rejected: "rating.hide_rejected";
    readonly set_rating: "rating.set_rating";
    readonly add_favorite: "rating.add_favorite";
    readonly remove_favorite: "rating.remove_favorite";
    readonly mark_rejected: "rating.mark_rejected";
    readonly unmark_rejected: "rating.unmark_rejected";
    readonly rejected_badge: "rating.rejected_badge";
    readonly rating_badge: "rating.rating_badge";
    readonly stars_out_of_five: "rating.stars_out_of_five";
  };
  readonly similar: {
    readonly title: "similar.title";
    readonly find_similar: "similar.find_similar";
    readonly loading: "similar.loading";
    readonly no_results: "similar.no_results";
    readonly similarity: "similar.similarity";
    readonly min_similarity: "similar.min_similarity";
    readonly visual: "similar.visual";
    readonly persons: "similar.persons";
    readonly date: "similar.date";
    readonly score: "similar.score";
    readonly mode_visual: "similar.mode_visual";
    readonly mode_color: "similar.mode_color";
    readonly mode_person: "similar.mode_person";
    readonly no_faces: "similar.no_faces";
    readonly no_histogram: "similar.no_histogram";
    readonly no_visual_features: "similar.no_visual_features";
  };
  readonly merge_suggestions: {
    readonly title: "merge_suggestions.title";
    readonly subtitle: "merge_suggestions.subtitle";
    readonly no_suggestions: "merge_suggestions.no_suggestions";
    readonly group_label: "merge_suggestions.group_label";
    readonly similarity: "merge_suggestions.similarity";
    readonly avg: "merge_suggestions.avg";
    readonly persons_count: "merge_suggestions.persons_count";
    readonly threshold: "merge_suggestions.threshold";
    readonly all_reviewed: "merge_suggestions.all_reviewed";
    readonly merged_success: "merge_suggestions.merged_success";
    readonly loading: "merge_suggestions.loading";
    readonly load_error: "merge_suggestions.load_error";
    readonly error_self_merge: "merge_suggestions.error_self_merge";
    readonly person_fallback: "merge_suggestions.person_fallback";
  };
  readonly stats: {
    readonly reset_series: "stats.reset_series";
    readonly series_selected_count: "stats.series_selected_count";
    readonly more_series_scroll: "stats.more_series_scroll";
    readonly series_limit: "stats.series_limit";
    readonly no_series_selected: "stats.no_series_selected";
    readonly chart_series: "stats.chart_series";
    readonly show_chart_data: "stats.show_chart_data";
    readonly help: "stats.help";
    readonly title: "stats.title";
    readonly tabs: {
      readonly gear: "stats.tabs.gear";
      readonly settings: "stats.tabs.settings";
      readonly timeline: "stats.tabs.timeline";
      readonly correlations: "stats.tabs.correlations";
    };
    readonly charts: {
      readonly camera_bodies: "stats.charts.camera_bodies";
      readonly lenses: "stats.charts.lenses";
      readonly camera_lens_combos: "stats.charts.camera_lens_combos";
      readonly iso_distribution: "stats.charts.iso_distribution";
      readonly aperture_usage: "stats.charts.aperture_usage";
      readonly focal_length: "stats.charts.focal_length";
      readonly shutter_speed: "stats.charts.shutter_speed";
      readonly photos_per_month: "stats.charts.photos_per_month";
      readonly photos_per_year: "stats.charts.photos_per_year";
      readonly day_of_week: "stats.charts.day_of_week";
      readonly hour_of_day: "stats.charts.hour_of_day";
      readonly hours_heatmap: "stats.charts.hours_heatmap";
      readonly top_days: "stats.charts.top_days";
      readonly lens_sweet_spot: "stats.charts.lens_sweet_spot";
      readonly quality_progression: "stats.charts.quality_progression";
      readonly camera_noise: "stats.charts.camera_noise";
      readonly composition_effectiveness: "stats.charts.composition_effectiveness";
      readonly category_distribution: "stats.charts.category_distribution";
      readonly score_distribution: "stats.charts.score_distribution";
    };
    readonly correlations: {
      readonly x_axis: "stats.correlations.x_axis";
      readonly y_metrics: "stats.correlations.y_metrics";
      readonly group_by: "stats.correlations.group_by";
      readonly chart_type: "stats.correlations.chart_type";
      readonly min_samples: "stats.correlations.min_samples";
      readonly none: "stats.correlations.none";
      readonly select_metric: "stats.correlations.select_metric";
      readonly error: "stats.correlations.error";
      readonly buckets: "stats.correlations.buckets";
      readonly dimensions: {
        readonly iso: "stats.correlations.dimensions.iso";
        readonly f_stop: "stats.correlations.dimensions.f_stop";
        readonly focal_length: "stats.correlations.dimensions.focal_length";
        readonly camera_model: "stats.correlations.dimensions.camera_model";
        readonly lens_model: "stats.correlations.dimensions.lens_model";
        readonly date_month: "stats.correlations.dimensions.date_month";
        readonly date_year: "stats.correlations.dimensions.date_year";
        readonly composition_pattern: "stats.correlations.dimensions.composition_pattern";
        readonly category: "stats.correlations.dimensions.category";
        readonly aggregate: "stats.correlations.dimensions.aggregate";
        readonly aesthetic: "stats.correlations.dimensions.aesthetic";
        readonly tech_sharpness: "stats.correlations.dimensions.tech_sharpness";
        readonly comp_score: "stats.correlations.dimensions.comp_score";
        readonly face_quality: "stats.correlations.dimensions.face_quality";
        readonly color_score: "stats.correlations.dimensions.color_score";
        readonly exposure_score: "stats.correlations.dimensions.exposure_score";
        readonly noise_sigma: "stats.correlations.dimensions.noise_sigma";
        readonly contrast_score: "stats.correlations.dimensions.contrast_score";
        readonly mean_saturation: "stats.correlations.dimensions.mean_saturation";
        readonly face_ratio: "stats.correlations.dimensions.face_ratio";
        readonly star_rating: "stats.correlations.dimensions.star_rating";
      };
      readonly metrics: {
        readonly aggregate: "stats.correlations.metrics.aggregate";
        readonly aesthetic: "stats.correlations.metrics.aesthetic";
        readonly tech_sharpness: "stats.correlations.metrics.tech_sharpness";
        readonly noise_sigma: "stats.correlations.metrics.noise_sigma";
        readonly comp_score: "stats.correlations.metrics.comp_score";
        readonly face_quality: "stats.correlations.metrics.face_quality";
        readonly color_score: "stats.correlations.metrics.color_score";
        readonly exposure_score: "stats.correlations.metrics.exposure_score";
        readonly contrast_score: "stats.correlations.metrics.contrast_score";
        readonly dynamic_range_stops: "stats.correlations.metrics.dynamic_range_stops";
        readonly mean_saturation: "stats.correlations.metrics.mean_saturation";
        readonly isolation_bonus: "stats.correlations.metrics.isolation_bonus";
        readonly quality_score: "stats.correlations.metrics.quality_score";
        readonly power_point_score: "stats.correlations.metrics.power_point_score";
        readonly leading_lines_score: "stats.correlations.metrics.leading_lines_score";
        readonly eye_sharpness: "stats.correlations.metrics.eye_sharpness";
        readonly face_sharpness: "stats.correlations.metrics.face_sharpness";
        readonly face_ratio: "stats.correlations.metrics.face_ratio";
        readonly face_confidence: "stats.correlations.metrics.face_confidence";
        readonly histogram_spread: "stats.correlations.metrics.histogram_spread";
        readonly mean_luminance: "stats.correlations.metrics.mean_luminance";
        readonly star_rating: "stats.correlations.metrics.star_rating";
        readonly topiq_score: "stats.correlations.metrics.topiq_score";
      };
      readonly chart_types: {
        readonly line: "stats.correlations.chart_types.line";
        readonly area: "stats.correlations.chart_types.area";
        readonly bar: "stats.correlations.chart_types.bar";
        readonly horizontalBar: "stats.correlations.chart_types.horizontalBar";
        readonly radar: "stats.correlations.chart_types.radar";
        readonly scatter: "stats.correlations.chart_types.scatter";
      };
      readonly presets: {
        readonly label: "stats.correlations.presets.label";
        readonly scores_by_year: "stats.correlations.presets.scores_by_year";
        readonly noise_vs_iso: "stats.correlations.presets.noise_vs_iso";
        readonly score_by_category: "stats.correlations.presets.score_by_category";
        readonly score_by_focal_length: "stats.correlations.presets.score_by_focal_length";
      };
    };
    readonly axes: {
      readonly count: "stats.axes.count";
      readonly photos: "stats.axes.photos";
      readonly score: "stats.axes.score";
      readonly avg_score: "stats.axes.avg_score";
      readonly iso: "stats.axes.iso";
      readonly aperture: "stats.axes.aperture";
      readonly focal_length: "stats.axes.focal_length";
      readonly shutter_speed: "stats.axes.shutter_speed";
      readonly month: "stats.axes.month";
      readonly year: "stats.axes.year";
      readonly hour: "stats.axes.hour";
      readonly day_of_week: "stats.axes.day_of_week";
      readonly camera: "stats.axes.camera";
      readonly aggregate: "stats.axes.aggregate";
      readonly aesthetic: "stats.axes.aesthetic";
      readonly sharpness: "stats.axes.sharpness";
      readonly noise: "stats.axes.noise";
      readonly composition: "stats.axes.composition";
      readonly color: "stats.axes.color";
      readonly pattern: "stats.axes.pattern";
      readonly noise_level: "stats.axes.noise_level";
      readonly exposure: "stats.axes.exposure";
      readonly face_quality: "stats.axes.face_quality";
      readonly contrast: "stats.axes.contrast";
    };
    readonly days: {
      readonly sun: "stats.days.sun";
      readonly mon: "stats.days.mon";
      readonly tue: "stats.days.tue";
      readonly wed: "stats.days.wed";
      readonly thu: "stats.days.thu";
      readonly fri: "stats.days.fri";
      readonly sat: "stats.days.sat";
    };
    readonly total_photos: "stats.total_photos";
    readonly total_persons: "stats.total_persons";
    readonly avg_score: "stats.avg_score";
    readonly total_faces: "stats.total_faces";
    readonly date_range: "stats.date_range";
    readonly gear: "stats.gear";
    readonly cameras: "stats.cameras";
    readonly model: "stats.model";
    readonly count: "stats.count";
    readonly lenses: "stats.lenses";
    readonly category_distribution: "stats.category_distribution";
    readonly avg: "stats.avg";
    readonly score_distribution: "stats.score_distribution";
    readonly score_histogram: "stats.score_histogram";
    readonly export_csv: "stats.export_csv";
    readonly timeline: "stats.timeline";
    readonly photos_over_time: "stats.photos_over_time";
    readonly period: "stats.period";
    readonly top_cameras: "stats.top_cameras";
    readonly cameras_by_score: "stats.cameras_by_score";
    readonly lenses_by_score: "stats.lenses_by_score";
    readonly combos_by_score: "stats.combos_by_score";
    readonly categories_score_profile: "stats.categories_score_profile";
    readonly categories_aperture: "stats.categories_aperture";
    readonly categories_focal_length: "stats.categories_focal_length";
    readonly category_metric_title: "stats.category_metric_title";
    readonly category_metrics: {
      readonly avg_f_stop: "stats.category_metrics.avg_f_stop";
      readonly avg_focal_length: "stats.category_metrics.avg_focal_length";
      readonly avg_iso: "stats.category_metrics.avg_iso";
      readonly avg_score: "stats.category_metrics.avg_score";
      readonly avg_aesthetic: "stats.category_metrics.avg_aesthetic";
      readonly avg_sharpness: "stats.category_metrics.avg_sharpness";
      readonly avg_contrast: "stats.category_metrics.avg_contrast";
    };
    readonly categories_gear_profile: "stats.categories_gear_profile";
    readonly gear_profile_help: {
      readonly tooltip: "stats.gear_profile_help.tooltip";
      readonly description: "stats.gear_profile_help.description";
    };
    readonly avg_aesthetic: "stats.avg_aesthetic";
    readonly metric_correlations: "stats.metric_correlations";
    readonly correlation_description: "stats.correlation_description";
    readonly load_correlations: "stats.load_correlations";
    readonly weight_impact: {
      readonly title: "stats.weight_impact.title";
      readonly description: "stats.weight_impact.description";
      readonly load: "stats.weight_impact.load";
      readonly empty: "stats.weight_impact.empty";
      readonly configured: "stats.weight_impact.configured";
      readonly actual_impact: "stats.weight_impact.actual_impact";
      readonly dims: {
        readonly aesthetic: "stats.weight_impact.dims.aesthetic";
        readonly composition: "stats.weight_impact.dims.composition";
        readonly face_quality: "stats.weight_impact.dims.face_quality";
        readonly face_sharpness: "stats.weight_impact.dims.face_sharpness";
        readonly eye_sharpness: "stats.weight_impact.dims.eye_sharpness";
        readonly tech_sharpness: "stats.weight_impact.dims.tech_sharpness";
        readonly exposure: "stats.weight_impact.dims.exposure";
        readonly color: "stats.weight_impact.dims.color";
        readonly quality: "stats.weight_impact.dims.quality";
        readonly contrast: "stats.weight_impact.dims.contrast";
        readonly dynamic_range: "stats.weight_impact.dims.dynamic_range";
        readonly saturation: "stats.weight_impact.dims.saturation";
        readonly noise: "stats.weight_impact.dims.noise";
        readonly isolation: "stats.weight_impact.dims.isolation";
        readonly power_point: "stats.weight_impact.dims.power_point";
        readonly leading_lines: "stats.weight_impact.dims.leading_lines";
        readonly aesthetic_iaa: "stats.weight_impact.dims.aesthetic_iaa";
        readonly face_quality_iqa: "stats.weight_impact.dims.face_quality_iqa";
        readonly liqe: "stats.weight_impact.dims.liqe";
        readonly subject_sharpness: "stats.weight_impact.dims.subject_sharpness";
        readonly subject_prominence: "stats.weight_impact.dims.subject_prominence";
        readonly subject_placement: "stats.weight_impact.dims.subject_placement";
        readonly bg_separation: "stats.weight_impact.dims.bg_separation";
      };
    };
    readonly loading: "stats.loading";
    readonly no_data: "stats.no_data";
    readonly heatmap_tooltip: "stats.heatmap_tooltip";
    readonly back: "stats.back";
    readonly focal_35mm: "stats.focal_35mm";
    readonly photos_per_year: "stats.photos_per_year";
    readonly filter: {
      readonly date_from: "stats.filter.date_from";
      readonly date_to: "stats.filter.date_to";
      readonly category: "stats.filter.category";
      readonly all_categories: "stats.filter.all_categories";
      readonly apply: "stats.filter.apply";
      readonly clear: "stats.filter.clear";
    };
    readonly categories: {
      readonly tab: "stats.categories.tab";
      readonly subtabs: {
        readonly breakdown: "stats.categories.subtabs.breakdown";
        readonly weights: "stats.categories.subtabs.weights";
        readonly correlations: "stats.categories.subtabs.correlations";
        readonly overlap: "stats.categories.subtabs.overlap";
      };
      readonly summary: {
        readonly total: "stats.categories.summary.total";
        readonly categorized: "stats.categories.summary.categorized";
        readonly uncategorized: "stats.categories.summary.uncategorized";
      };
      readonly breakdown: {
        readonly title: "stats.categories.breakdown.title";
        readonly photo_counts: "stats.categories.breakdown.photo_counts";
        readonly select_category: "stats.categories.breakdown.select_category";
        readonly avg_scores: "stats.categories.breakdown.avg_scores";
        readonly score_distribution: "stats.categories.breakdown.score_distribution";
      };
      readonly weights: {
        readonly title: "stats.categories.weights.title";
        readonly radar_title: "stats.categories.weights.radar_title";
        readonly radar_help: "stats.categories.weights.radar_help";
        readonly heatmap_title: "stats.categories.weights.heatmap_title";
        readonly heatmap_help: "stats.categories.weights.heatmap_help";
        readonly select_categories: "stats.categories.weights.select_categories";
        readonly editor_title: "stats.categories.weights.editor_title";
        readonly editor_intro: "stats.categories.weights.editor_intro";
        readonly select_to_edit: "stats.categories.weights.select_to_edit";
        readonly weights_section: "stats.categories.weights.weights_section";
        readonly weights_hint: "stats.categories.weights.weights_hint";
        readonly total_weight: "stats.categories.weights.total_weight";
        readonly normalize: "stats.categories.weights.normalize";
        readonly save: "stats.categories.weights.save";
        readonly saving: "stats.categories.weights.saving";
        readonly saved: "stats.categories.weights.saved";
        readonly save_error: "stats.categories.weights.save_error";
        readonly save_note: "stats.categories.weights.save_note";
        readonly recompute: "stats.categories.weights.recompute";
        readonly recomputing: "stats.categories.weights.recomputing";
        readonly recomputed: "stats.categories.weights.recomputed";
        readonly recompute_error: "stats.categories.weights.recompute_error";
        readonly corr_title: "stats.categories.weights.corr_title";
        readonly corr_hint: "stats.categories.weights.corr_hint";
        readonly corr_loading: "stats.categories.weights.corr_loading";
        readonly preview_title: "stats.categories.weights.preview_title";
        readonly preview_hint: "stats.categories.weights.preview_hint";
        readonly preview_loading: "stats.categories.weights.preview_loading";
        readonly current_label: "stats.categories.weights.current_label";
        readonly preview_label: "stats.categories.weights.preview_label";
        readonly current_avg: "stats.categories.weights.current_avg";
        readonly preview_avg: "stats.categories.weights.preview_avg";
        readonly delta: "stats.categories.weights.delta";
        readonly photos_improved: "stats.categories.weights.photos_improved";
        readonly photos_degraded: "stats.categories.weights.photos_degraded";
        readonly photos_unchanged: "stats.categories.weights.photos_unchanged";
        readonly modifiers_title: "stats.categories.weights.modifiers_title";
        readonly modifiers_hint: "stats.categories.weights.modifiers_hint";
        readonly bonus: "stats.categories.weights.bonus";
        readonly noise_tolerance: "stats.categories.weights.noise_tolerance";
        readonly skip_clipping: "stats.categories.weights.skip_clipping";
        readonly skip_oversaturation: "stats.categories.weights.skip_oversaturation";
        readonly clipping_multiplier: "stats.categories.weights.clipping_multiplier";
        readonly apply_blink_penalty: "stats.categories.weights.apply_blink_penalty";
      };
      readonly correlations: {
        readonly title: "stats.categories.correlations.title";
        readonly heatmap_title: "stats.categories.correlations.heatmap_title";
        readonly heatmap_help: "stats.categories.correlations.heatmap_help";
        readonly detail_title: "stats.categories.correlations.detail_title";
        readonly detail_help: "stats.categories.correlations.detail_help";
        readonly select_category: "stats.categories.correlations.select_category";
        readonly configured: "stats.categories.correlations.configured";
        readonly actual_r: "stats.categories.correlations.actual_r";
        readonly positive: "stats.categories.correlations.positive";
        readonly negative: "stats.categories.correlations.negative";
        readonly neutral: "stats.categories.correlations.neutral";
        readonly mismatch: "stats.categories.correlations.mismatch";
      };
      readonly overlap: {
        readonly title: "stats.categories.overlap.title";
        readonly loading: "stats.categories.overlap.loading";
        readonly top_overlaps: "stats.categories.overlap.top_overlaps";
        readonly pair: "stats.categories.overlap.pair";
        readonly overlap_count: "stats.categories.overlap.overlap_count";
        readonly per_category: "stats.categories.overlap.per_category";
        readonly priority: "stats.categories.overlap.priority";
        readonly assigned: "stats.categories.overlap.assigned";
        readonly matched: "stats.categories.overlap.matched";
        readonly captured: "stats.categories.overlap.captured";
        readonly uncategorized_photos: "stats.categories.overlap.uncategorized_photos";
      };
      readonly help_toggle: "stats.categories.help_toggle";
      readonly help: {
        readonly breakdown: "stats.categories.help.breakdown";
        readonly weights: "stats.categories.help.weights";
        readonly correlations: "stats.categories.help.correlations";
        readonly overlap: "stats.categories.help.overlap";
      };
      readonly dim_hints: {
        readonly aesthetic: "stats.categories.dim_hints.aesthetic";
        readonly composition: "stats.categories.dim_hints.composition";
        readonly face_quality: "stats.categories.dim_hints.face_quality";
        readonly eye_sharpness: "stats.categories.dim_hints.eye_sharpness";
        readonly tech_sharpness: "stats.categories.dim_hints.tech_sharpness";
        readonly exposure: "stats.categories.dim_hints.exposure";
        readonly color: "stats.categories.dim_hints.color";
        readonly quality: "stats.categories.dim_hints.quality";
        readonly contrast: "stats.categories.dim_hints.contrast";
        readonly dynamic_range: "stats.categories.dim_hints.dynamic_range";
        readonly isolation: "stats.categories.dim_hints.isolation";
        readonly leading_lines: "stats.categories.dim_hints.leading_lines";
      };
      readonly mod_hints: {
        readonly bonus: "stats.categories.mod_hints.bonus";
        readonly noise_tolerance: "stats.categories.mod_hints.noise_tolerance";
        readonly clipping_multiplier: "stats.categories.mod_hints.clipping_multiplier";
        readonly skip_clipping: "stats.categories.mod_hints.skip_clipping";
        readonly skip_oversaturation: "stats.categories.mod_hints.skip_oversaturation";
        readonly apply_blink_penalty: "stats.categories.mod_hints.apply_blink_penalty";
      };
      readonly dimensions: {
        readonly aesthetic: "stats.categories.dimensions.aesthetic";
        readonly composition: "stats.categories.dimensions.composition";
        readonly face_quality: "stats.categories.dimensions.face_quality";
        readonly eye_sharpness: "stats.categories.dimensions.eye_sharpness";
        readonly tech_sharpness: "stats.categories.dimensions.tech_sharpness";
        readonly exposure: "stats.categories.dimensions.exposure";
        readonly color: "stats.categories.dimensions.color";
        readonly quality: "stats.categories.dimensions.quality";
        readonly contrast: "stats.categories.dimensions.contrast";
        readonly dynamic_range: "stats.categories.dimensions.dynamic_range";
        readonly isolation: "stats.categories.dimensions.isolation";
        readonly leading_lines: "stats.categories.dimensions.leading_lines";
      };
    };
    readonly gear_metrics: {
      readonly count: "stats.gear_metrics.count";
      readonly avg_score: "stats.gear_metrics.avg_score";
      readonly avg_aesthetic: "stats.gear_metrics.avg_aesthetic";
      readonly avg_sharpness: "stats.gear_metrics.avg_sharpness";
      readonly avg_composition: "stats.gear_metrics.avg_composition";
      readonly avg_exposure: "stats.gear_metrics.avg_exposure";
      readonly avg_color: "stats.gear_metrics.avg_color";
      readonly avg_iso: "stats.gear_metrics.avg_iso";
      readonly avg_f_stop: "stats.gear_metrics.avg_f_stop";
      readonly avg_focal_length: "stats.gear_metrics.avg_focal_length";
      readonly avg_face_count: "stats.gear_metrics.avg_face_count";
      readonly avg_monochrome: "stats.gear_metrics.avg_monochrome";
      readonly avg_dynamic_range: "stats.gear_metrics.avg_dynamic_range";
      readonly usage_timeline: "stats.gear_metrics.usage_timeline";
    };
    readonly gear_metric_label: "stats.gear_metric_label";
    readonly profile_series: "stats.profile_series";
    readonly profile_series_count: "stats.profile_series_count";
  };
  readonly login: {
    readonly title: "login.title";
    readonly password_label: "login.password_label";
    readonly placeholder: "login.placeholder";
    readonly submit: "login.submit";
    readonly invalid_password: "login.invalid_password";
    readonly username_label: "login.username_label";
    readonly username_placeholder: "login.username_placeholder";
    readonly invalid_credentials: "login.invalid_credentials";
  };
  readonly edition: {
    readonly label: "edition.label";
    readonly unlock_title: "edition.unlock_title";
    readonly unlock_description: "edition.unlock_description";
    readonly unlock_button: "edition.unlock_button";
    readonly lock_title: "edition.lock_title";
    readonly lock_failed: "edition.lock_failed";
    readonly password_placeholder: "edition.password_placeholder";
    readonly invalid_password: "edition.invalid_password";
    readonly read_only_hint: "edition.read_only_hint";
  };
  readonly nav: {
    readonly gallery: "nav.gallery";
    readonly gallery_tooltip: "nav.gallery_tooltip";
    readonly stats: "nav.stats";
    readonly persons: "nav.persons";
    readonly compare: "nav.compare";
    readonly albums: "nav.albums";
    readonly culling: "nav.culling";
    readonly scenes: "nav.scenes";
    readonly memories: "nav.memories";
    readonly timeline: "nav.timeline";
    readonly folders: "nav.folders";
    readonly map: "nav.map";
    readonly capsules: "nav.capsules";
    readonly junk_sweep: "nav.junk_sweep";
    readonly help: "nav.help";
    readonly more: "nav.more";
    readonly navigation: "nav.navigation";
    readonly page_actions: "nav.page_actions";
    readonly tooltips: {
      readonly albums: "nav.tooltips.albums";
      readonly capsules: "nav.tooltips.capsules";
      readonly timeline: "nav.tooltips.timeline";
      readonly folders: "nav.tooltips.folders";
      readonly persons: "nav.tooltips.persons";
      readonly map: "nav.tooltips.map";
      readonly culling: "nav.tooltips.culling";
      readonly scenes: "nav.tooltips.scenes";
      readonly junk_sweep: "nav.tooltips.junk_sweep";
      readonly stats: "nav.tooltips.stats";
      readonly compare: "nav.tooltips.compare";
    };
  };
  readonly auth: {
    readonly logout: "auth.logout";
    readonly username: "auth.username";
    readonly password: "auth.password";
    readonly login: "auth.login";
    readonly invalid_credentials: "auth.invalid_credentials";
    readonly error: "auth.error";
    readonly config_unreadable: "auth.config_unreadable";
    readonly storage_blocked: "auth.storage_blocked";
    readonly user_menu: "auth.user_menu";
  };
  readonly gallery: {
    readonly face_outlines: "gallery.face_outlines";
    readonly criteria: {
      readonly field_labels: {
        readonly blinks_only: "gallery.criteria.field_labels.blinks_only";
        readonly duplicates_only: "gallery.criteria.field_labels.duplicates_only";
        readonly hide_brackets: "gallery.criteria.field_labels.hide_brackets";
        readonly hide_panoramas: "gallery.criteria.field_labels.hide_panoramas";
      };
      readonly recent_collections: "gallery.criteria.recent_collections";
      readonly recent_help: "gallery.criteria.recent_help";
      readonly recent_album: "gallery.criteria.recent_album";
      readonly recent_filter_count: "gallery.criteria.recent_filter_count";
      readonly clear_history: "gallery.criteria.clear_history";
      readonly quick_help: "gallery.criteria.quick_help";
      readonly label: "gallery.criteria.label";
      readonly visibility: "gallery.criteria.visibility";
      readonly remove: "gallery.criteria.remove";
      readonly ranked: "gallery.criteria.ranked";
      readonly ranked_help: "gallery.criteria.ranked_help";
      readonly exact: "gallery.criteria.exact";
      readonly pinned: "gallery.criteria.pinned";
      readonly similarity: "gallery.criteria.similarity";
      readonly no_location: "gallery.criteria.no_location";
      readonly logic: {
        readonly title: "gallery.criteria.logic.title";
        readonly filtered: "gallery.criteria.logic.filtered";
        readonly all_groups: "gallery.criteria.logic.all_groups";
        readonly all_people: "gallery.criteria.logic.all_people";
        readonly text: "gallery.criteria.logic.text";
        readonly tag: "gallery.criteria.logic.tag";
        readonly literal_text: "gallery.criteria.logic.literal_text";
        readonly smart_album: "gallery.criteria.logic.smart_album";
        readonly manual_album: "gallery.criteria.logic.manual_album";
        readonly set_scope: "gallery.criteria.logic.set_scope";
        readonly visibility: "gallery.criteria.logic.visibility";
        readonly hidden_values: "gallery.criteria.logic.hidden_values";
        readonly similar_help: "gallery.criteria.logic.similar_help";
        readonly similar_paused: "gallery.criteria.logic.similar_paused";
        readonly paused_people: "gallery.criteria.logic.paused_people";
        readonly paused_visibility: "gallery.criteria.logic.paused_visibility";
        readonly type_defaults: "gallery.criteria.logic.type_defaults";
        readonly any_people: "gallery.criteria.logic.any_people";
      };
    };
    readonly reset_display: "gallery.reset_display";
    readonly help: "gallery.help";
    readonly hidden_banner: {
      readonly message: "gallery.hidden_banner.message";
      readonly some_hidden: "gallery.hidden_banner.some_hidden";
      readonly show_all: "gallery.hidden_banner.show_all";
      readonly restore: "gallery.hidden_banner.restore";
      readonly showing_all: "gallery.hidden_banner.showing_all";
      readonly reason_bursts: "gallery.hidden_banner.reason_bursts";
      readonly reason_blinks: "gallery.hidden_banner.reason_blinks";
      readonly reason_duplicates: "gallery.hidden_banner.reason_duplicates";
      readonly reason_brackets: "gallery.hidden_banner.reason_brackets";
      readonly reason_panoramas: "gallery.hidden_banner.reason_panoramas";
      readonly reason_rejected: "gallery.hidden_banner.reason_rejected";
    };
    readonly render_migration: {
      readonly message: "gallery.render_migration.message";
      readonly command_hint: "gallery.render_migration.command_hint";
    };
    readonly set_scope: {
      readonly message: "gallery.set_scope.message";
      readonly partial: "gallery.set_scope.partial";
    };
    readonly pinned: {
      readonly chip: "gallery.pinned.chip";
      readonly chip_plural: "gallery.pinned.chip_plural";
      readonly clear: "gallery.pinned.clear";
    };
    readonly all_photos: "gallery.all_photos";
    readonly collection_totals_compact: "gallery.collection_totals_compact";
    readonly sort: "gallery.sort";
    readonly sort_current: "gallery.sort_current";
    readonly sort_aggregate: "gallery.sort_aggregate";
    readonly sort_aesthetic: "gallery.sort_aesthetic";
    readonly sort_date: "gallery.sort_date";
    readonly sort_composition: "gallery.sort_composition";
    readonly sort_face_quality: "gallery.sort_face_quality";
    readonly sort_my_taste: "gallery.sort_my_taste";
    readonly sort_relevance: "gallery.sort_relevance";
    readonly my_taste_badge_tooltip: "gallery.my_taste_badge_tooltip";
    readonly my_taste_badge_unmeasured: "gallery.my_taste_badge_unmeasured";
    readonly sort_desc: "gallery.sort_desc";
    readonly sort_asc: "gallery.sort_asc";
    readonly filters: "gallery.filters";
    readonly search_placeholder: "gallery.search_placeholder";
    readonly search_chip: "gallery.search_chip";
    readonly semantic_search_chip: "gallery.semantic_search_chip";
    readonly collection: {
      readonly all_photos: "gallery.collection.all_photos";
      readonly label: "gallery.collection.label";
      readonly remove_filter: "gallery.collection.remove_filter";
    };
    readonly semantic_search: "gallery.semantic_search";
    readonly semantic_search_placeholder: "gallery.semantic_search_placeholder";
    readonly clear_search: "gallery.clear_search";
    readonly clear_semantic_search: "gallery.clear_semantic_search";
    readonly photo_count_one: "gallery.photo_count_one";
    readonly photo_count: "gallery.photo_count";
    readonly no_photos: "gallery.no_photos";
    readonly first_scan: {
      readonly hint: "gallery.first_scan.hint";
      readonly native: "gallery.first_scan.native";
      readonly docker: "gallery.first_scan.docker";
      readonly unlock: "gallery.first_scan.unlock";
      readonly guide: "gallery.first_scan.guide";
    };
    readonly load_error: {
      readonly message: "gallery.load_error.message";
      readonly retry: "gallery.load_error.retry";
      readonly page_failed: "gallery.load_error.page_failed";
    };
    readonly camera: "gallery.camera";
    readonly lens: "gallery.lens";
    readonly tag: "gallery.tag";
    readonly person: "gallery.person";
    readonly person_add: "gallery.person_add";
    readonly all: "gallery.all";
    readonly aggregate_score: "gallery.aggregate_score";
    readonly sort_score: "gallery.sort_score";
    readonly score_range: "gallery.score_range";
    readonly aesthetic_range: "gallery.aesthetic_range";
    readonly topiq_range: "gallery.topiq_range";
    readonly face_count_range: "gallery.face_count_range";
    readonly face_quality_range: "gallery.face_quality_range";
    readonly composition_range: "gallery.composition_range";
    readonly hide_details: "gallery.hide_details";
    readonly tooltip_mode: {
      readonly label: "gallery.tooltip_mode.label";
      readonly hover: "gallery.tooltip_mode.hover";
      readonly click: "gallery.tooltip_mode.click";
      readonly panel: "gallery.tooltip_mode.panel";
      readonly off: "gallery.tooltip_mode.off";
      readonly panel_empty: "gallery.tooltip_mode.panel_empty";
      readonly panel_deselect: "gallery.tooltip_mode.panel_deselect";
      readonly details: "gallery.tooltip_mode.details";
    };
    readonly panel_activation: {
      readonly label: "gallery.panel_activation.label";
      readonly hover: "gallery.panel_activation.hover";
      readonly click: "gallery.panel_activation.click";
      readonly both: "gallery.panel_activation.both";
    };
    readonly panel_side: {
      readonly filters: "gallery.panel_side.filters";
      readonly details: "gallery.panel_side.details";
      readonly left: "gallery.panel_side.left";
      readonly right: "gallery.panel_side.right";
      readonly tip: "gallery.panel_side.tip";
      readonly resize_filters: "gallery.panel_side.resize_filters";
      readonly resize_details: "gallery.panel_side.resize_details";
    };
    readonly hide_blinks: "gallery.hide_blinks";
    readonly hide_bursts: "gallery.hide_bursts";
    readonly hide_duplicates: "gallery.hide_duplicates";
    readonly sequence_override: {
      readonly label: "gallery.sequence_override.label";
      readonly all: "gallery.sequence_override.all";
      readonly any: "gallery.sequence_override.any";
      readonly suppressed: "gallery.sequence_override.suppressed";
      readonly forced: "gallery.sequence_override.forced";
      readonly badge: "gallery.sequence_override.badge";
      readonly badge_suppressed: "gallery.sequence_override.badge_suppressed";
      readonly badge_bracket: "gallery.sequence_override.badge_bracket";
    };
    readonly reset_filters: "gallery.reset_filters";
    readonly scroll_to_top: "gallery.scroll_to_top";
    readonly scan_action: "gallery.scan_action";
    readonly photo_grid: "gallery.photo_grid";
    readonly unknown_person: "gallery.unknown_person";
    readonly selection: {
      readonly cover_only: "gallery.selection.cover_only";
      readonly move_bar: "gallery.selection.move_bar";
      readonly move_bar_help: "gallery.selection.move_bar_help";
      readonly select: "gallery.selection.select";
      readonly outside_loaded: "gallery.selection.outside_loaded";
      readonly exclusions: "gallery.selection.exclusions";
      readonly count: "gallery.selection.count";
      readonly cleared_by_view: "gallery.selection.cleared_by_view";
      readonly clear: "gallery.selection.clear";
      readonly copy_filenames: "gallery.selection.copy_filenames";
      readonly copy_filename: "gallery.selection.copy_filename";
      readonly download: "gallery.selection.download";
      readonly copied: "gallery.selection.copied";
      readonly favorite: "gallery.selection.favorite";
      readonly reject: "gallery.selection.reject";
      readonly rate: "gallery.selection.rate";
      readonly batch_favorited: "gallery.selection.batch_favorited";
      readonly batch_rejected: "gallery.selection.batch_rejected";
      readonly batch_rated: "gallery.selection.batch_rated";
      readonly batch_partial: "gallery.selection.batch_partial";
      readonly select_all: "gallery.selection.select_all";
      readonly invert: "gallery.selection.invert";
      readonly compare: "gallery.selection.compare";
      readonly actions: "gallery.selection.actions";
      readonly edit_metadata: "gallery.selection.edit_metadata";
      readonly clear_rating: "gallery.selection.clear_rating";
      readonly explicit_required: "gallery.selection.explicit_required";
      readonly mark_sequence: "gallery.selection.mark_sequence";
      readonly edit_tags: "gallery.selection.edit_tags";
      readonly mark_panorama: "gallery.selection.mark_panorama";
      readonly mark_hdr_panorama: "gallery.selection.mark_hdr_panorama";
      readonly marked_panorama: "gallery.selection.marked_panorama";
      readonly mark_needs_two: "gallery.selection.mark_needs_two";
      readonly mark_needs_paths: "gallery.selection.mark_needs_paths";
      readonly mark_too_many: "gallery.selection.mark_too_many";
      readonly view_scope_active: "gallery.selection.view_scope_active";
      readonly view_scope_except: "gallery.selection.view_scope_except";
      readonly view_scope_offer: "gallery.selection.view_scope_offer";
      readonly view_scope_select_all: "gallery.selection.view_scope_select_all";
      readonly view_scope_confirm_title: "gallery.selection.view_scope_confirm_title";
      readonly view_scope_confirm_message: "gallery.selection.view_scope_confirm_message";
      readonly view_scope_copy_message: "gallery.selection.view_scope_copy_message";
      readonly view_scope_album_message: "gallery.selection.view_scope_album_message";
      readonly view_scope_mismatch: "gallery.selection.view_scope_mismatch";
      readonly view_scope_empty: "gallery.selection.view_scope_empty";
      readonly paths_too_many: "gallery.selection.paths_too_many";
      readonly download_confirm_title: "gallery.selection.download_confirm_title";
      readonly download_confirm_message: "gallery.selection.download_confirm_message";
      readonly download_progress: "gallery.selection.download_progress";
      readonly download_progress_failed: "gallery.selection.download_progress_failed";
      readonly download_done: "gallery.selection.download_done";
      readonly download_done_one: "gallery.selection.download_done_one";
      readonly download_partial: "gallery.selection.download_partial";
      readonly download_cancelled: "gallery.selection.download_cancelled";
      readonly mark_bracket: "gallery.selection.mark_bracket";
      readonly marked_bracket: "gallery.selection.marked_bracket";
      readonly targets: {
        readonly title: "gallery.selection.targets.title";
        readonly explicit: "gallery.selection.targets.explicit";
        readonly view: "gallery.selection.targets.view";
        readonly loaded: "gallery.selection.targets.loaded";
        readonly manual: "gallery.selection.targets.manual";
        readonly stack_count: "gallery.selection.targets.stack_count";
      };
      readonly compare_queue_limit: "gallery.selection.compare_queue_limit";
      readonly compare_queue_requirements: "gallery.selection.compare_queue_requirements";
    };
    readonly keep_top: {
      readonly label: "gallery.keep_top.label";
      readonly help: "gallery.keep_top.help";
      readonly preview: "gallery.keep_top.preview";
      readonly apply: "gallery.keep_top.apply";
      readonly selected: "gallery.keep_top.selected";
      readonly truncated: "gallery.keep_top.truncated";
    };
    readonly composition_pattern: "gallery.composition_pattern";
    readonly sidebar: {
      readonly count_scope: "gallery.sidebar.count_scope";
      readonly count_scope_options: "gallery.sidebar.count_scope_options";
      readonly count_scope_types: "gallery.sidebar.count_scope_types";
      readonly count_scope_badges: "gallery.sidebar.count_scope_badges";
      readonly display: "gallery.sidebar.display";
      readonly categories: "gallery.sidebar.categories";
      readonly equipment: "gallery.sidebar.equipment";
      readonly content: "gallery.sidebar.content";
      readonly quality: "gallery.sidebar.quality";
      readonly date: "gallery.sidebar.date";
      readonly face: "gallery.sidebar.face";
      readonly composition: "gallery.sidebar.composition";
      readonly technical: "gallery.sidebar.technical";
      readonly extended_quality: "gallery.sidebar.extended_quality";
      readonly saliency: "gallery.sidebar.saliency";
      readonly exposure_range: "gallery.sidebar.exposure_range";
      readonly ratings: "gallery.sidebar.ratings";
      readonly add_filter: "gallery.sidebar.add_filter";
      readonly semantic_search: "gallery.sidebar.semantic_search";
      readonly location: "gallery.sidebar.location";
      readonly folder: "gallery.sidebar.folder";
      readonly persons: "gallery.sidebar.persons";
      readonly smart_album_filter_notice: "gallery.sidebar.smart_album_filter_notice";
      readonly virtual_scroll: "gallery.sidebar.virtual_scroll";
      readonly any: "gallery.sidebar.any";
      readonly find_filter: "gallery.sidebar.find_filter";
      readonly clear_find_filter: "gallery.sidebar.clear_find_filter";
      readonly no_filters_match: "gallery.sidebar.no_filters_match";
      readonly color_quality: "gallery.sidebar.color_quality";
      readonly moments: "gallery.sidebar.moments";
      readonly tabs: {
        readonly find: "gallery.sidebar.tabs.find";
        readonly source: "gallery.sidebar.tabs.source";
        readonly technical: "gallery.sidebar.tabs.technical";
        readonly review: "gallery.sidebar.tabs.review";
        readonly quality: "gallery.sidebar.tabs.quality";
        readonly subject: "gallery.sidebar.tabs.subject";
        readonly display: "gallery.sidebar.tabs.display";
        readonly aria_label: "gallery.sidebar.tabs.aria_label";
        readonly active_count: "gallery.sidebar.tabs.active_count";
      };
      readonly refine_help: {
        readonly hide_blinks: "gallery.sidebar.refine_help.hide_blinks";
        readonly hide_bursts: "gallery.sidebar.refine_help.hide_bursts";
        readonly hide_duplicates: "gallery.sidebar.refine_help.hide_duplicates";
        readonly hide_brackets: "gallery.sidebar.refine_help.hide_brackets";
        readonly hide_panoramas: "gallery.sidebar.refine_help.hide_panoramas";
        readonly review_status: "gallery.sidebar.refine_help.review_status";
        readonly hide_rejected: "gallery.sidebar.refine_help.hide_rejected";
        readonly manual_faces_need_review: "gallery.sidebar.refine_help.manual_faces_need_review";
        readonly sequence_override: "gallery.sidebar.refine_help.sequence_override";
        readonly favorites_only: "gallery.sidebar.refine_help.favorites_only";
        readonly monochrome_only: "gallery.sidebar.refine_help.monochrome_only";
        readonly file_state: "gallery.sidebar.refine_help.file_state";
      };
      readonly review: {
        readonly decision: "gallery.sidebar.review.decision";
        readonly rejected: "gallery.sidebar.review.rejected";
        readonly files: "gallery.sidebar.review.files";
        readonly sets: "gallery.sidebar.review.sets";
        readonly bursts: "gallery.sidebar.review.bursts";
        readonly duplicates: "gallery.sidebar.review.duplicates";
        readonly blinks: "gallery.sidebar.review.blinks";
        readonly brackets: "gallery.sidebar.review.brackets";
        readonly panoramas: "gallery.sidebar.review.panoramas";
        readonly edition: "gallery.sidebar.review.edition";
        readonly value_aria: "gallery.sidebar.review.value_aria";
        readonly values: {
          readonly all: "gallery.sidebar.review.values.all";
          readonly undecided: "gallery.sidebar.review.values.undecided";
          readonly kept: "gallery.sidebar.review.values.kept";
          readonly rejected: "gallery.sidebar.review.values.rejected";
          readonly best_frame: "gallery.sidebar.review.values.best_frame";
          readonly all_frames: "gallery.sidebar.review.values.all_frames";
          readonly hidden: "gallery.sidebar.review.values.hidden";
          readonly shown: "gallery.sidebar.review.values.shown";
          readonly only_these: "gallery.sidebar.review.values.only_these";
          readonly base_exposure: "gallery.sidebar.review.values.base_exposure";
          readonly middle_frame: "gallery.sidebar.review.values.middle_frame";
          readonly only_rejected: "gallery.sidebar.review.values.only_rejected";
          readonly on_disk: "gallery.sidebar.review.values.on_disk";
          readonly gone: "gallery.sidebar.review.values.gone";
        };
        readonly desc: {
          readonly decision_all: "gallery.sidebar.review.desc.decision_all";
          readonly decision_undecided: "gallery.sidebar.review.desc.decision_undecided";
          readonly decision_kept: "gallery.sidebar.review.desc.decision_kept";
          readonly decision_rejected: "gallery.sidebar.review.desc.decision_rejected";
          readonly bursts_best: "gallery.sidebar.review.desc.bursts_best";
          readonly bursts_all: "gallery.sidebar.review.desc.bursts_all";
          readonly duplicates_hide: "gallery.sidebar.review.desc.duplicates_hide";
          readonly duplicates_show: "gallery.sidebar.review.desc.duplicates_show";
          readonly duplicates_only: "gallery.sidebar.review.desc.duplicates_only";
          readonly blinks_hide: "gallery.sidebar.review.desc.blinks_hide";
          readonly blinks_show: "gallery.sidebar.review.desc.blinks_show";
          readonly blinks_only: "gallery.sidebar.review.desc.blinks_only";
          readonly brackets_base: "gallery.sidebar.review.desc.brackets_base";
          readonly brackets_all: "gallery.sidebar.review.desc.brackets_all";
          readonly panoramas_middle: "gallery.sidebar.review.desc.panoramas_middle";
          readonly panoramas_all: "gallery.sidebar.review.desc.panoramas_all";
          readonly rejected_hide: "gallery.sidebar.review.desc.rejected_hide";
          readonly rejected_show: "gallery.sidebar.review.desc.rejected_show";
          readonly rejected_only: "gallery.sidebar.review.desc.rejected_only";
          readonly files_on_disk: "gallery.sidebar.review.desc.files_on_disk";
          readonly files_gone: "gallery.sidebar.review.desc.files_gone";
          readonly files_all: "gallery.sidebar.review.desc.files_all";
        };
        readonly quick: "gallery.sidebar.review.quick";
        readonly rejected_locked: "gallery.sidebar.review.rejected_locked";
        readonly rejected_locked_gone: "gallery.sidebar.review.rejected_locked_gone";
        readonly rejected_locked_all: "gallery.sidebar.review.rejected_locked_all";
        readonly rating_any: "gallery.sidebar.review.rating_any";
        readonly rating_min: "gallery.sidebar.review.rating_min";
        readonly rating_range: "gallery.sidebar.review.rating_range";
        readonly rating_help: "gallery.sidebar.review.rating_help";
      };
      readonly metric_help: {
        readonly score_range: "gallery.sidebar.metric_help.score_range";
        readonly aesthetic_range: "gallery.sidebar.metric_help.aesthetic_range";
        readonly quality_score_range: "gallery.sidebar.metric_help.quality_score_range";
        readonly aesthetic_iaa_range: "gallery.sidebar.metric_help.aesthetic_iaa_range";
        readonly face_quality_iqa_range: "gallery.sidebar.metric_help.face_quality_iqa_range";
        readonly liqe_range: "gallery.sidebar.metric_help.liqe_range";
        readonly qrealign_range: "gallery.sidebar.metric_help.qrealign_range";
        readonly aesthetic_v25_range: "gallery.sidebar.metric_help.aesthetic_v25_range";
        readonly deqa_range: "gallery.sidebar.metric_help.deqa_range";
        readonly face_count_range: "gallery.sidebar.metric_help.face_count_range";
        readonly face_quality_range: "gallery.sidebar.metric_help.face_quality_range";
        readonly eye_sharpness_range: "gallery.sidebar.metric_help.eye_sharpness_range";
        readonly face_sharpness_range: "gallery.sidebar.metric_help.face_sharpness_range";
        readonly face_ratio_range: "gallery.sidebar.metric_help.face_ratio_range";
        readonly face_confidence_range: "gallery.sidebar.metric_help.face_confidence_range";
        readonly composition_range: "gallery.sidebar.metric_help.composition_range";
        readonly power_point_range: "gallery.sidebar.metric_help.power_point_range";
        readonly leading_lines_range: "gallery.sidebar.metric_help.leading_lines_range";
        readonly isolation_range: "gallery.sidebar.metric_help.isolation_range";
        readonly subject_sharpness_range: "gallery.sidebar.metric_help.subject_sharpness_range";
        readonly subject_prominence_range: "gallery.sidebar.metric_help.subject_prominence_range";
        readonly subject_placement_range: "gallery.sidebar.metric_help.subject_placement_range";
        readonly bg_separation_range: "gallery.sidebar.metric_help.bg_separation_range";
        readonly moment_confidence_range: "gallery.sidebar.metric_help.moment_confidence_range";
        readonly sharpness_range: "gallery.sidebar.metric_help.sharpness_range";
        readonly exposure_range: "gallery.sidebar.metric_help.exposure_range";
        readonly color_range: "gallery.sidebar.metric_help.color_range";
        readonly contrast_range: "gallery.sidebar.metric_help.contrast_range";
        readonly saturation_range: "gallery.sidebar.metric_help.saturation_range";
        readonly noise_range: "gallery.sidebar.metric_help.noise_range";
        readonly dynamic_range: "gallery.sidebar.metric_help.dynamic_range";
        readonly luminance_range: "gallery.sidebar.metric_help.luminance_range";
        readonly histogram_range: "gallery.sidebar.metric_help.histogram_range";
        readonly channel_clip_highlight_range: "gallery.sidebar.metric_help.channel_clip_highlight_range";
        readonly channel_clip_shadow_range: "gallery.sidebar.metric_help.channel_clip_shadow_range";
        readonly iso_range: "gallery.sidebar.metric_help.iso_range";
        readonly aperture_range: "gallery.sidebar.metric_help.aperture_range";
        readonly focal_range: "gallery.sidebar.metric_help.focal_range";
        readonly star_rating_range: "gallery.sidebar.metric_help.star_rating_range";
        readonly quality_tier: "gallery.sidebar.metric_help.quality_tier";
        readonly color_temp: "gallery.sidebar.metric_help.color_temp";
        readonly hue_bucket: "gallery.sidebar.metric_help.hue_bucket";
        readonly file_type: "gallery.sidebar.metric_help.file_type";
        readonly raw_companion: "gallery.sidebar.metric_help.raw_companion";
      };
      readonly pins: {
        readonly title: "gallery.sidebar.pins.title";
        readonly hint: "gallery.sidebar.pins.hint";
        readonly add: "gallery.sidebar.pins.add";
        readonly remove: "gallery.sidebar.pins.remove";
        readonly limit: "gallery.sidebar.pins.limit";
        readonly help: "gallery.sidebar.pins.help";
      };
      readonly active_view: {
        readonly label: "gallery.sidebar.active_view.label";
        readonly show: "gallery.sidebar.active_view.show";
        readonly none: "gallery.sidebar.active_view.none";
        readonly elsewhere: "gallery.sidebar.active_view.elsewhere";
      };
    };
    readonly semantic_search_info: "gallery.semantic_search_info";
    readonly semantic_search_threshold: "gallery.semantic_search_threshold";
    readonly semantic_search_threshold_hint: "gallery.semantic_search_threshold_hint";
    readonly select_on_map: "gallery.select_on_map";
    readonly gps_radius: "gallery.gps_radius";
    readonly favorites_only: "gallery.favorites_only";
    readonly monochrome_only: "gallery.monochrome_only";
    readonly thumbnail_size: "gallery.thumbnail_size";
    readonly layout_mode: "gallery.layout_mode";
    readonly layout_grid: "gallery.layout_grid";
    readonly layout_mosaic: "gallery.layout_mosaic";
    readonly date_from: "gallery.date_from";
    readonly date_to: "gallery.date_to";
    readonly sharpness_range: "gallery.sharpness_range";
    readonly exposure_range: "gallery.exposure_range";
    readonly color_range: "gallery.color_range";
    readonly contrast_range: "gallery.contrast_range";
    readonly eye_sharpness_range: "gallery.eye_sharpness_range";
    readonly face_sharpness_range: "gallery.face_sharpness_range";
    readonly iso_range: "gallery.iso_range";
    readonly aperture_range: "gallery.aperture_range";
    readonly focal_range: "gallery.focal_range";
    readonly dynamic_range: "gallery.dynamic_range";
    readonly noise_range: "gallery.noise_range";
    readonly quality_score_range: "gallery.quality_score_range";
    readonly face_ratio_range: "gallery.face_ratio_range";
    readonly face_confidence_range: "gallery.face_confidence_range";
    readonly power_point_range: "gallery.power_point_range";
    readonly leading_lines_range: "gallery.leading_lines_range";
    readonly isolation_range: "gallery.isolation_range";
    readonly saturation_range: "gallery.saturation_range";
    readonly luminance_range: "gallery.luminance_range";
    readonly histogram_range: "gallery.histogram_range";
    readonly star_rating_range: "gallery.star_rating_range";
    readonly aesthetic_iaa_range: "gallery.aesthetic_iaa_range";
    readonly face_quality_iqa_range: "gallery.face_quality_iqa_range";
    readonly liqe_range: "gallery.liqe_range";
    readonly qrealign_range: "gallery.qrealign_range";
    readonly aesthetic_v25_range: "gallery.aesthetic_v25_range";
    readonly deqa_range: "gallery.deqa_range";
    readonly subject_sharpness_range: "gallery.subject_sharpness_range";
    readonly subject_prominence_range: "gallery.subject_prominence_range";
    readonly subject_placement_range: "gallery.subject_placement_range";
    readonly bg_separation_range: "gallery.bg_separation_range";
    readonly no_geolocation: "gallery.no_geolocation";
    readonly gps_clear: "gallery.gps_clear";
    readonly choose_folder: "gallery.choose_folder";
    readonly folder_clear: "gallery.folder_clear";
    readonly all_folders: "gallery.all_folders";
    readonly use_this_folder: "gallery.use_this_folder";
    readonly loading_photos: "gallery.loading_photos";
    readonly quality_tier: "gallery.quality_tier";
    readonly quality_tiers: {
      readonly excellent: "gallery.quality_tiers.excellent";
      readonly good: "gallery.quality_tiers.good";
      readonly fair: "gallery.quality_tiers.fair";
      readonly poor: "gallery.quality_tiers.poor";
    };
    readonly color_temp: "gallery.color_temp";
    readonly color_temps: {
      readonly warm: "gallery.color_temps.warm";
      readonly cool: "gallery.color_temps.cool";
      readonly neutral: "gallery.color_temps.neutral";
    };
    readonly file_type: "gallery.file_type";
    readonly file_types: {
      readonly jpeg: "gallery.file_types.jpeg";
      readonly raw: "gallery.file_types.raw";
      readonly heif: "gallery.file_types.heif";
      readonly other: "gallery.file_types.other";
    };
    readonly raw_companion: "gallery.raw_companion";
    readonly raw_companions: {
      readonly yes: "gallery.raw_companions.yes";
      readonly no: "gallery.raw_companions.no";
    };
    readonly hue: "gallery.hue";
    readonly hue_buckets: {
      readonly red: "gallery.hue_buckets.red";
      readonly orange: "gallery.hue_buckets.orange";
      readonly yellow: "gallery.hue_buckets.yellow";
      readonly green: "gallery.hue_buckets.green";
      readonly cyan: "gallery.hue_buckets.cyan";
      readonly blue: "gallery.hue_buckets.blue";
      readonly purple: "gallery.hue_buckets.purple";
      readonly magenta: "gallery.hue_buckets.magenta";
    };
    readonly moment_confidence_range: "gallery.moment_confidence_range";
    readonly compare: {
      readonly title: "gallery.compare.title";
      readonly hint: "gallery.compare.hint";
      readonly reset_zoom: "gallery.compare.reset_zoom";
      readonly linked: "gallery.compare.linked";
      readonly independent: "gallery.compare.independent";
      readonly link_help: "gallery.compare.link_help";
      readonly reference: "gallery.compare.reference";
      readonly candidate: "gallery.compare.candidate";
      readonly promote: "gallery.compare.promote";
      readonly preview_loading: "gallery.compare.preview_loading";
      readonly preview_ready: "gallery.compare.preview_ready";
      readonly preview_failed: "gallery.compare.preview_failed";
      readonly two_up: "gallery.compare.two_up";
      readonly two_up_help: "gallery.compare.two_up_help";
      readonly previous_candidate: "gallery.compare.previous_candidate";
      readonly next_candidate: "gallery.compare.next_candidate";
      readonly candidate_position: "gallery.compare.candidate_position";
      readonly remove_pane: "gallery.compare.remove_pane";
      readonly restore: "gallery.compare.restore";
      readonly queue: "gallery.compare.queue";
      readonly queue_label: "gallery.compare.queue_label";
      readonly rendition: {
        readonly thumbnail: "gallery.compare.rendition.thumbnail";
        readonly preview: "gallery.compare.rendition.preview";
        readonly source: "gallery.compare.rendition.source";
        readonly loading: "gallery.compare.rendition.loading";
        readonly ready: "gallery.compare.rendition.ready";
        readonly failed: "gallery.compare.rendition.failed";
        readonly fit: "gallery.compare.rendition.fit";
        readonly zoom_in: "gallery.compare.rendition.zoom_in";
        readonly zoom_out: "gallery.compare.rendition.zoom_out";
        readonly scale_help: "gallery.compare.rendition.scale_help";
        readonly limit: "gallery.compare.rendition.limit";
        readonly fit_short: "gallery.compare.rendition.fit_short";
        readonly sources: "gallery.compare.rendition.sources";
        readonly fallback: "gallery.compare.rendition.fallback";
        readonly source_fallback: "gallery.compare.rendition.source_fallback";
      };
      readonly inspection: {
        readonly title: "gallery.compare.inspection.title";
        readonly magnification: "gallery.compare.inspection.magnification";
        readonly shared_person: "gallery.compare.inspection.shared_person";
        readonly partial: "gallery.compare.inspection.partial";
        readonly help: "gallery.compare.inspection.help";
        readonly no_correspondence: "gallery.compare.inspection.no_correspondence";
        readonly suggested_face: "gallery.compare.inspection.suggested_face";
        readonly suggested_subject: "gallery.compare.inspection.suggested_subject";
        readonly no_crop: "gallery.compare.inspection.no_crop";
        readonly choose_face: "gallery.compare.inspection.choose_face";
        readonly manual_fallback: "gallery.compare.inspection.manual_fallback";
        readonly review_link: "gallery.compare.inspection.review_link";
        readonly keyboard: "gallery.compare.inspection.keyboard";
        readonly toggle_help: "gallery.compare.inspection.toggle_help";
      };
      readonly assign_hint: "gallery.compare.assign_hint";
      readonly assign_photo: "gallery.compare.assign_photo";
      readonly queue_total: "gallery.compare.queue_total";
      readonly pane_c: "gallery.compare.pane_c";
      readonly pane_d: "gallery.compare.pane_d";
      readonly assign_pane_hint: "gallery.compare.assign_pane_hint";
      readonly zoom_overview: "gallery.compare.zoom_overview";
    };
    readonly clipping: {
      readonly badge_highlight: "gallery.clipping.badge_highlight";
      readonly badge_shadow: "gallery.clipping.badge_shadow";
    };
    readonly channel_clip_highlight_range: "gallery.channel_clip_highlight_range";
    readonly channel_clip_shadow_range: "gallery.channel_clip_shadow_range";
    readonly card_actions: {
      readonly title: "gallery.card_actions.title";
      readonly hint: "gallery.card_actions.hint";
      readonly move_up: "gallery.card_actions.move_up";
      readonly move_down: "gallery.card_actions.move_down";
      readonly reset: "gallery.card_actions.reset";
      readonly open: "gallery.card_actions.open";
    };
    readonly review_progress: {
      readonly title: "gallery.review_progress.title";
      readonly counts: "gallery.review_progress.counts";
      readonly complete: "gallery.review_progress.complete";
      readonly start: "gallery.review_progress.start";
      readonly resume: "gallery.review_progress.resume";
      readonly browser: "gallery.review_progress.browser";
      readonly show_toggle: "gallery.review_progress.show_toggle";
    };
    readonly manual_faces_need_review: "gallery.manual_faces_need_review";
    readonly manual_faces_review_hint: "gallery.manual_faces_review_hint";
    readonly faces_need_names: "gallery.faces_need_names";
    readonly faces_need_names_hint: "gallery.faces_need_names_hint";
    readonly faces_need_names_readonly_hint: "gallery.faces_need_names_readonly_hint";
    readonly help_none: "gallery.help_none";
    readonly notices: {
      readonly collapsed: "gallery.notices.collapsed";
      readonly collapsed_plural: "gallery.notices.collapsed_plural";
      readonly collapse: "gallery.notices.collapse";
      readonly dismiss_all: "gallery.notices.dismiss_all";
    };
    readonly person_chip: {
      readonly name_placeholder: "gallery.person_chip.name_placeholder";
      readonly rename_placeholder: "gallery.person_chip.rename_placeholder";
      readonly named: "gallery.person_chip.named";
      readonly error: "gallery.person_chip.error";
      readonly remove: "gallery.person_chip.remove";
    };
    readonly rating_preview: {
      readonly title: "gallery.rating_preview.title";
      readonly target: "gallery.rating_preview.target";
      readonly scope: "gallery.rating_preview.scope";
      readonly observed: "gallery.rating_preview.observed";
      readonly unknown: "gallery.rating_preview.unknown";
      readonly operation: "gallery.rating_preview.operation";
      readonly clear: "gallery.rating_preview.clear";
      readonly clear_plan: "gallery.rating_preview.clear_plan";
      readonly set_plan: "gallery.rating_preview.set_plan";
      readonly boundary: "gallery.rating_preview.boundary";
      readonly whole_scope: "gallery.rating_preview.whole_scope";
    };
    readonly review_navigation: {
      readonly advance: "gallery.review_navigation.advance";
      readonly help: "gallery.review_navigation.help";
    };
    readonly people_match: {
      readonly title: "gallery.people_match.title";
      readonly all: "gallery.people_match.all";
      readonly any: "gallery.people_match.any";
      readonly hint: "gallery.people_match.hint";
      readonly limit: "gallery.people_match.limit";
    };
    readonly tag_groups: {
      readonly title: "gallery.tag_groups.title";
      readonly hint: "gallery.tag_groups.hint";
      readonly enter_hint: "gallery.tag_groups.enter_hint";
      readonly name: "gallery.tag_groups.name";
      readonly any: "gallery.tag_groups.any";
      readonly all: "gallery.tag_groups.all";
      readonly none: "gallery.tag_groups.none";
      readonly limit: "gallery.tag_groups.limit";
      readonly invalid_name: "gallery.tag_groups.invalid_name";
      readonly invalid: "gallery.tag_groups.invalid";
      readonly remove: "gallery.tag_groups.remove";
      readonly clear: "gallery.tag_groups.clear";
      readonly help: "gallery.tag_groups.help";
    };
    readonly no_capture_date: "gallery.no_capture_date";
    readonly measurements: {
      readonly title: "gallery.measurements.title";
      readonly help: "gallery.measurements.help";
      readonly metric: "gallery.measurements.metric";
      readonly policy: "gallery.measurements.policy";
      readonly default: "gallery.measurements.default";
      readonly include_missing: "gallery.measurements.include_missing";
      readonly missing_only: "gallery.measurements.missing_only";
      readonly measured_only: "gallery.measurements.measured_only";
      readonly invalid: "gallery.measurements.invalid";
      readonly clear: "gallery.measurements.clear";
    };
    readonly layout_list: "gallery.layout_list";
    readonly metadata: {
      readonly not_recorded: "gallery.metadata.not_recorded";
      readonly lens: "gallery.metadata.lens";
      readonly photo_actions: "gallery.metadata.photo_actions";
      readonly unrated: "gallery.metadata.unrated";
      readonly undecided: "gallery.metadata.undecided";
    };
    readonly proposal: {
      readonly title: "gallery.proposal.title";
      readonly replace: "gallery.proposal.replace";
      readonly merge: "gallery.proposal.merge";
      readonly reset: "gallery.proposal.reset";
      readonly remove_named: "gallery.proposal.remove_named";
      readonly remove: "gallery.proposal.remove";
      readonly unrepresented: "gallery.proposal.unrepresented";
      readonly acknowledge: "gallery.proposal.acknowledge";
      readonly whole_view: "gallery.proposal.whole_view";
      readonly apply: "gallery.proposal.apply";
      readonly changed: "gallery.proposal.changed";
      readonly load_error: "gallery.proposal.load_error";
      readonly fraction: "gallery.proposal.fraction";
      readonly effective: "gallery.proposal.effective";
      readonly empty: "gallery.proposal.empty";
      readonly conflict: "gallery.proposal.conflict";
      readonly retry: "gallery.proposal.retry";
      readonly invalid: "gallery.proposal.invalid";
    };
    readonly zero_stars: "gallery.zero_stars";
    readonly zero_stars_help_title: "gallery.zero_stars_help_title";
    readonly zero_stars_help: "gallery.zero_stars_help";
    readonly semantic_search_help: "gallery.semantic_search_help";
    readonly filters_notice: {
      readonly message: "gallery.filters_notice.message";
      readonly message_plural: "gallery.filters_notice.message_plural";
      readonly reset: "gallery.filters_notice.reset";
    };
    readonly tile_fit: {
      readonly label: "gallery.tile_fit.label";
      readonly square: "gallery.tile_fit.square";
      readonly natural: "gallery.tile_fit.natural";
    };
    readonly review_controls_hint: "gallery.review_controls_hint";
    readonly display_controls_hint: "gallery.display_controls_hint";
    readonly sort_direction: "gallery.sort_direction";
    readonly display_tips: {
      readonly thumbnail_size: "gallery.display_tips.thumbnail_size";
      readonly face_outlines: "gallery.display_tips.face_outlines";
      readonly hide_details: "gallery.display_tips.hide_details";
      readonly fast_scrolling: "gallery.display_tips.fast_scrolling";
      readonly card_buttons: "gallery.display_tips.card_buttons";
      readonly tooltip_mode: "gallery.display_tips.tooltip_mode";
      readonly tile_fit: "gallery.display_tips.tile_fit";
      readonly reset_display: "gallery.display_tips.reset_display";
    };
    readonly file_state: {
      readonly trashed: "gallery.file_state.trashed";
      readonly moved: "gallery.file_state.moved";
      readonly missing: "gallery.file_state.missing";
    };
  };
  readonly composition_patterns: {
    readonly none: "composition_patterns.none";
    readonly center: "composition_patterns.center";
    readonly rule_of_thirds: "composition_patterns.rule_of_thirds";
    readonly golden_ratio: "composition_patterns.golden_ratio";
    readonly triangle: "composition_patterns.triangle";
    readonly left_right: "composition_patterns.left_right";
    readonly diagonal_down: "composition_patterns.diagonal_down";
    readonly diagonal: "composition_patterns.diagonal";
    readonly symmetric: "composition_patterns.symmetric";
    readonly curved: "composition_patterns.curved";
    readonly radial: "composition_patterns.radial";
    readonly vanishing_point: "composition_patterns.vanishing_point";
    readonly pattern: "composition_patterns.pattern";
    readonly fill_frame: "composition_patterns.fill_frame";
    readonly top_bottom: "composition_patterns.top_bottom";
    readonly surround: "composition_patterns.surround";
    readonly diagonal_up: "composition_patterns.diagonal_up";
    readonly quarter: "composition_patterns.quarter";
    readonly cross: "composition_patterns.cross";
  };
  readonly category_names: {
    readonly default: "category_names.default";
    readonly portrait: "category_names.portrait";
    readonly group_portrait: "category_names.group_portrait";
    readonly landscape: "category_names.landscape";
    readonly street: "category_names.street";
    readonly macro: "category_names.macro";
    readonly architecture: "category_names.architecture";
    readonly wildlife: "category_names.wildlife";
    readonly aerial: "category_names.aerial";
    readonly concert: "category_names.concert";
    readonly night: "category_names.night";
    readonly astro: "category_names.astro";
    readonly art: "category_names.art";
    readonly food: "category_names.food";
    readonly sports: "category_names.sports";
    readonly urban: "category_names.urban";
    readonly aurora: "category_names.aurora";
    readonly minimalist: "category_names.minimalist";
    readonly vehicle: "category_names.vehicle";
    readonly long_exposure: "category_names.long_exposure";
    readonly vintage: "category_names.vintage";
    readonly travel: "category_names.travel";
    readonly dramatic: "category_names.dramatic";
    readonly monochrome: "category_names.monochrome";
    readonly abstract: "category_names.abstract";
    readonly cinematic: "category_names.cinematic";
    readonly human_others: "category_names.human_others";
    readonly "(uncategorized)": "category_names.(uncategorized)";
    readonly weather: "category_names.weather";
    readonly fashion: "category_names.fashion";
    readonly silhouette: "category_names.silhouette";
    readonly portrait_bw: "category_names.portrait_bw";
    readonly golden_hour: "category_names.golden_hour";
    readonly blue_hour: "category_names.blue_hour";
    readonly product: "category_names.product";
    readonly candid: "category_names.candid";
  };
  readonly comparison: {
    readonly title: "comparison.title";
    readonly unavailable_commercial: "comparison.unavailable_commercial";
    readonly category: "comparison.category";
    readonly weights: "comparison.weights";
    readonly weight_sliders: "comparison.weight_sliders";
    readonly total: "comparison.total";
    readonly should_be_100: "comparison.should_be_100";
    readonly dim: {
      readonly aesthetic: "comparison.dim.aesthetic";
      readonly composition: "comparison.dim.composition";
      readonly face_quality: "comparison.dim.face_quality";
      readonly face_sharpness: "comparison.dim.face_sharpness";
      readonly eye_sharpness: "comparison.dim.eye_sharpness";
      readonly tech_sharpness: "comparison.dim.tech_sharpness";
      readonly exposure: "comparison.dim.exposure";
      readonly color: "comparison.dim.color";
      readonly quality: "comparison.dim.quality";
      readonly contrast: "comparison.dim.contrast";
      readonly dynamic_range: "comparison.dim.dynamic_range";
      readonly saturation: "comparison.dim.saturation";
      readonly noise: "comparison.dim.noise";
      readonly isolation: "comparison.dim.isolation";
      readonly power_point: "comparison.dim.power_point";
      readonly leading_lines: "comparison.dim.leading_lines";
      readonly aesthetic_iaa: "comparison.dim.aesthetic_iaa";
      readonly face_quality_iqa: "comparison.dim.face_quality_iqa";
      readonly liqe: "comparison.dim.liqe";
      readonly subject_sharpness: "comparison.dim.subject_sharpness";
      readonly subject_prominence: "comparison.dim.subject_prominence";
      readonly subject_placement: "comparison.dim.subject_placement";
      readonly bg_separation: "comparison.dim.bg_separation";
    };
    readonly save: "comparison.save";
    readonly optimize: "comparison.optimize";
    readonly optimized: "comparison.optimized";
    readonly not_enough_data: "comparison.not_enough_data";
    readonly reset: "comparison.reset";
    readonly preview: "comparison.preview";
    readonly top_n_photos: "comparison.top_n_photos";
    readonly refresh_preview: "comparison.refresh_preview";
    readonly score: "comparison.score";
    readonly no_preview: "comparison.no_preview";
    readonly snapshots: "comparison.snapshots";
    readonly save_snapshot: "comparison.save_snapshot";
    readonly snapshot_name: "comparison.snapshot_name";
    readonly saved_snapshots: "comparison.saved_snapshots";
    readonly restore: "comparison.restore";
    readonly delete: "comparison.delete";
    readonly delete_not_supported: "comparison.delete_not_supported";
    readonly no_snapshots: "comparison.no_snapshots";
    readonly correlation: "comparison.correlation";
    readonly weight_correlation: "comparison.weight_correlation";
    readonly correlation_description: "comparison.correlation_description";
    readonly load_correlation: "comparison.load_correlation";
    readonly sample_size: "comparison.sample_size";
    readonly weights_saved: "comparison.weights_saved";
    readonly weights_reset: "comparison.weights_reset";
    readonly snapshot_saved: "comparison.snapshot_saved";
    readonly snapshot_restored: "comparison.snapshot_restored";
    readonly scores_stale: "comparison.scores_stale";
    readonly scores_recalculated: "comparison.scores_recalculated";
    readonly recalculate: "comparison.recalculate";
    readonly recalculating: "comparison.recalculating";
    readonly error_recalculating: "comparison.error_recalculating";
    readonly snapshot_deleted: "comparison.snapshot_deleted";
    readonly error_loading_categories: "comparison.error_loading_categories";
    readonly error_loading_weights: "comparison.error_loading_weights";
    readonly error_saving_weights: "comparison.error_saving_weights";
    readonly error_optimizing: "comparison.error_optimizing";
    readonly error_loading_preview: "comparison.error_loading_preview";
    readonly error_loading_snapshots: "comparison.error_loading_snapshots";
    readonly error_saving_snapshot: "comparison.error_saving_snapshot";
    readonly error_restoring_snapshot: "comparison.error_restoring_snapshot";
    readonly error_deleting_snapshot: "comparison.error_deleting_snapshot";
    readonly error_loading_correlation: "comparison.error_loading_correlation";
    readonly compare_tab: "comparison.compare_tab";
    readonly compare_description: "comparison.compare_description";
    readonly start_comparing: "comparison.start_comparing";
    readonly tie: "comparison.tie";
    readonly skip: "comparison.skip";
    readonly no_more_pairs: "comparison.no_more_pairs";
    readonly comparisons_completed: "comparison.comparisons_completed";
    readonly error_loading_pair: "comparison.error_loading_pair";
    readonly error_submitting: "comparison.error_submitting";
    readonly snapshots_description: "comparison.snapshots_description";
    readonly apply_suggested: "comparison.apply_suggested";
    readonly suggestions_tab: "comparison.suggestions_tab";
    readonly suggestions_locked_tooltip: "comparison.suggestions_locked_tooltip";
    readonly suggestions_insufficient: "comparison.suggestions_insufficient";
    readonly top_before: "comparison.top_before";
    readonly top_after: "comparison.top_after";
    readonly top_after_hint: "comparison.top_after_hint";
    readonly recompute_category: "comparison.recompute_category";
    readonly recompute_needed: "comparison.recompute_needed";
    readonly weight_property: "comparison.weight_property";
    readonly weight_current: "comparison.weight_current";
    readonly weight_suggested: "comparison.weight_suggested";
    readonly no_data_yet: "comparison.no_data_yet";
    readonly error_loading_suggestions: "comparison.error_loading_suggestions";
    readonly save_tooltip: "comparison.save_tooltip";
    readonly optimize_tooltip: "comparison.optimize_tooltip";
    readonly reset_tooltip: "comparison.reset_tooltip";
    readonly recalculate_tooltip: "comparison.recalculate_tooltip";
    readonly recalculated: "comparison.recalculated";
    readonly modifiers: "comparison.modifiers";
    readonly modifiers_description: "comparison.modifiers_description";
    readonly modifier: {
      readonly bonus: "comparison.modifier.bonus";
      readonly bonus_hint: "comparison.modifier.bonus_hint";
      readonly noise_tolerance: "comparison.modifier.noise_tolerance";
      readonly noise_tolerance_hint: "comparison.modifier.noise_tolerance_hint";
      readonly clipping_multiplier: "comparison.modifier.clipping_multiplier";
      readonly clipping_multiplier_hint: "comparison.modifier.clipping_multiplier_hint";
      readonly skip_clipping_penalty: "comparison.modifier.skip_clipping_penalty";
      readonly skip_clipping_penalty_hint: "comparison.modifier.skip_clipping_penalty_hint";
      readonly skip_oversaturation_penalty: "comparison.modifier.skip_oversaturation_penalty";
      readonly skip_oversaturation_penalty_hint: "comparison.modifier.skip_oversaturation_penalty_hint";
      readonly apply_blink_penalty: "comparison.modifier.apply_blink_penalty";
      readonly apply_blink_penalty_hint: "comparison.modifier.apply_blink_penalty_hint";
    };
    readonly filters: "comparison.filters";
    readonly filters_description: "comparison.filters_description";
    readonly filter: {
      readonly required_tags: "comparison.filter.required_tags";
      readonly required_tags_hint: "comparison.filter.required_tags_hint";
      readonly excluded_tags: "comparison.filter.excluded_tags";
      readonly excluded_tags_hint: "comparison.filter.excluded_tags_hint";
      readonly tags_placeholder: "comparison.filter.tags_placeholder";
      readonly tag_match_mode: "comparison.filter.tag_match_mode";
      readonly tag_match_mode_hint: "comparison.filter.tag_match_mode_hint";
      readonly tag_match_any: "comparison.filter.tag_match_any";
      readonly tag_match_all: "comparison.filter.tag_match_all";
      readonly has_face: "comparison.filter.has_face";
      readonly has_face_hint: "comparison.filter.has_face_hint";
      readonly is_monochrome: "comparison.filter.is_monochrome";
      readonly is_monochrome_hint: "comparison.filter.is_monochrome_hint";
      readonly is_silhouette: "comparison.filter.is_silhouette";
      readonly is_silhouette_hint: "comparison.filter.is_silhouette_hint";
      readonly is_group_portrait: "comparison.filter.is_group_portrait";
      readonly is_group_portrait_hint: "comparison.filter.is_group_portrait_hint";
      readonly face_ratio: "comparison.filter.face_ratio";
      readonly face_ratio_hint: "comparison.filter.face_ratio_hint";
      readonly face_count: "comparison.filter.face_count";
      readonly face_count_hint: "comparison.filter.face_count_hint";
      readonly iso: "comparison.filter.iso";
      readonly iso_hint: "comparison.filter.iso_hint";
      readonly shutter_speed: "comparison.filter.shutter_speed";
      readonly shutter_speed_hint: "comparison.filter.shutter_speed_hint";
      readonly focal_length: "comparison.filter.focal_length";
      readonly focal_length_hint: "comparison.filter.focal_length_hint";
      readonly f_stop: "comparison.filter.f_stop";
      readonly f_stop_hint: "comparison.filter.f_stop_hint";
      readonly luminance: "comparison.filter.luminance";
      readonly luminance_hint: "comparison.filter.luminance_hint";
      readonly any: "comparison.filter.any";
      readonly boolean_true: "comparison.filter.boolean_true";
      readonly boolean_false: "comparison.filter.boolean_false";
      readonly min: "comparison.filter.min";
      readonly max: "comparison.filter.max";
    };
    readonly validation: {
      readonly bonus_range: "comparison.validation.bonus_range";
      readonly noise_tolerance_range: "comparison.validation.noise_tolerance_range";
      readonly clipping_multiplier_range: "comparison.validation.clipping_multiplier_range";
      readonly ratio_range: "comparison.validation.ratio_range";
      readonly non_negative: "comparison.validation.non_negative";
      readonly shutter_range: "comparison.validation.shutter_range";
      readonly min_gt_max: "comparison.validation.min_gt_max";
    };
    readonly context: {
      readonly tab_label: "comparison.context.tab_label";
      readonly picker_description: "comparison.context.picker_description";
      readonly context_picker: "comparison.context.context_picker";
      readonly default: "comparison.context.default";
      readonly action_stage: "comparison.context.action_stage";
      readonly party_event: "comparison.context.party_event";
      readonly portrait_session: "comparison.context.portrait_session";
      readonly wildlife: "comparison.context.wildlife";
      readonly landscape: "comparison.context.landscape";
      readonly motorsport: "comparison.context.motorsport";
      readonly global_order_title: "comparison.context.global_order_title";
      readonly global_order_description: "comparison.context.global_order_description";
      readonly pinned_default_note: "comparison.context.pinned_default_note";
      readonly priorities_saved: "comparison.context.priorities_saved";
      readonly error_loading_categories: "comparison.context.error_loading_categories";
      readonly error_saving_priorities: "comparison.context.error_saving_priorities";
      readonly error_loading_contexts: "comparison.context.error_loading_contexts";
      readonly promote_title: "comparison.context.promote_title";
      readonly excluded_title: "comparison.context.excluded_title";
      readonly no_promotions: "comparison.context.no_promotions";
      readonly no_exclusions: "comparison.context.no_exclusions";
      readonly delta_description: "comparison.context.delta_description";
      readonly promote_description: "comparison.context.promote_description";
      readonly excluded_description: "comparison.context.excluded_description";
      readonly add_promotion: "comparison.context.add_promotion";
      readonly remove_promotion: "comparison.context.remove_promotion";
      readonly move_up: "comparison.context.move_up";
      readonly move_down: "comparison.context.move_down";
      readonly context_saved: "comparison.context.context_saved";
      readonly error_saving_context: "comparison.context.error_saving_context";
      readonly effective_order_title: "comparison.context.effective_order_title";
      readonly overlap_title: "comparison.context.overlap_title";
      readonly overlap_description: "comparison.context.overlap_description";
      readonly overlap_column_category: "comparison.context.overlap_column_category";
      readonly overlap_column_assigned: "comparison.context.overlap_column_assigned";
      readonly overlap_column_matched: "comparison.context.overlap_column_matched";
      readonly overlap_column_captured: "comparison.context.overlap_column_captured";
      readonly overlap_empty: "comparison.context.overlap_empty";
      readonly overlap_pairs_title: "comparison.context.overlap_pairs_title";
      readonly refresh_overlap: "comparison.context.refresh_overlap";
      readonly error_loading_overlap: "comparison.context.error_loading_overlap";
      readonly stale_notice: "comparison.context.stale_notice";
      readonly recompute_now: "comparison.context.recompute_now";
      readonly recompute_progress: "comparison.context.recompute_progress";
      readonly recompute_eta: "comparison.context.recompute_eta";
      readonly recompute_done: "comparison.context.recompute_done";
      readonly recompute_failed: "comparison.context.recompute_failed";
      readonly recompute_unknown: "comparison.context.recompute_unknown";
      readonly recompute_conflict: "comparison.context.recompute_conflict";
      readonly error_recompute: "comparison.context.error_recompute";
      readonly explainer_title: "comparison.context.explainer_title";
      readonly explainer_subtitle: "comparison.context.explainer_subtitle";
      readonly explainer_current_category: "comparison.context.explainer_current_category";
      readonly explainer_already_in_category: "comparison.context.explainer_already_in_category";
      readonly explainer_no_conflicts: "comparison.context.explainer_no_conflicts";
      readonly explainer_conflicts_title: "comparison.context.explainer_conflicts_title";
      readonly explainer_suggestions_title: "comparison.context.explainer_suggestions_title";
      readonly explainer_error: "comparison.context.explainer_error";
    };
  };
  readonly scan: {
    readonly phase: {
      readonly gather: "scan.phase.gather";
      readonly scoring: "scan.phase.scoring";
      readonly bursts: "scan.phase.bursts";
      readonly sequences: "scan.phase.sequences";
      readonly tagging: "scan.phase.tagging";
      readonly vec: "scan.phase.vec";
      readonly done: "scan.phase.done";
      readonly moments: "scan.phase.moments";
      readonly junk: "scan.phase.junk";
      readonly recompute: "scan.phase.recompute";
    };
    readonly title: "scan.title";
    readonly start_button: "scan.start_button";
    readonly close: "scan.close";
    readonly get_started: "scan.get_started";
    readonly loading_directories: "scan.loading_directories";
    readonly no_directories: "scan.no_directories";
    readonly pick_directory: "scan.pick_directory";
    readonly starting: "scan.starting";
    readonly running: "scan.running";
    readonly completed: "scan.completed";
    readonly failed: "scan.failed";
    readonly idle: "scan.idle";
    readonly status_unavailable: "scan.status_unavailable";
    readonly retry_status: "scan.retry_status";
    readonly checking_status: "scan.checking_status";
    readonly start_unconfirmed: "scan.start_unconfirmed";
    readonly stopped: "scan.stopped";
    readonly last_observed_output: "scan.last_observed_output";
    readonly status_unknown: "scan.status_unknown";
    readonly history: {
      readonly title: "scan.history.title";
      readonly help: "scan.history.help";
      readonly refresh: "scan.history.refresh";
      readonly older: "scan.history.older";
      readonly read_error: "scan.history.read_error";
      readonly empty: "scan.history.empty";
      readonly counts: "scan.history.counts";
      readonly retained: "scan.history.retained";
      readonly completed_failures: "scan.history.completed_failures";
      readonly unknown: "scan.history.unknown";
      readonly states: {
        readonly running: "scan.history.states.running";
        readonly completed: "scan.history.states.completed";
        readonly interrupted: "scan.history.states.interrupted";
        readonly failed: "scan.history.states.failed";
      };
      readonly stages: {
        readonly load: "scan.history.stages.load";
        readonly decode_timeout: "scan.history.stages.decode_timeout";
        readonly score: "scan.history.stages.score";
        readonly save: "scan.history.stages.save";
        readonly composition: "scan.history.stages.composition";
        readonly embedding: "scan.history.stages.embedding";
        readonly gpu_thread: "scan.history.stages.gpu_thread";
        readonly other: "scan.history.stages.other";
      };
      readonly pipeline: "scan.history.pipeline";
      readonly job_identity: "scan.history.job_identity";
    };
    readonly stop_button: "scan.stop_button";
    readonly stop_confirm: "scan.stop_confirm";
    readonly stop_consequence: "scan.stop_consequence";
    readonly stop_unconfirmed: "scan.stop_unconfirmed";
    readonly stopping: "scan.stopping";
    readonly ended_after_stop: "scan.ended_after_stop";
    readonly retry: {
      readonly preview: "scan.retry.preview";
      readonly title: "scan.retry.title";
      readonly scope: "scan.retry.scope";
      readonly boundary: "scan.retry.boundary";
      readonly files: "scan.retry.files";
      readonly more_files: "scan.retry.more_files";
      readonly expiry: "scan.retry.expiry";
      readonly apply: "scan.retry.apply";
      readonly expired: "scan.retry.expired";
      readonly preview_error: "scan.retry.preview_error";
      readonly submitted: "scan.retry.submitted";
      readonly read_receipt: "scan.retry.read_receipt";
      readonly unconfirmed: "scan.retry.unconfirmed";
      readonly not_started: "scan.retry.not_started";
      readonly omissions: {
        readonly missing: "scan.retry.omissions.missing";
        readonly not_file: "scan.retry.omissions.not_file";
        readonly unsupported: "scan.retry.omissions.unsupported";
        readonly duplicate: "scan.retry.omissions.duplicate";
        readonly raw_paired: "scan.retry.omissions.raw_paired";
      };
    };
    readonly step: {
      readonly decode: "scan.step.decode";
      readonly models: "scan.step.models";
      readonly analyze: "scan.step.analyze";
      readonly save: "scan.step.save";
    };
    readonly analyze: {
      readonly content: "scan.analyze.content";
      readonly quality: "scan.analyze.quality";
      readonly subject: "scan.analyze.subject";
      readonly composition: "scan.analyze.composition";
      readonly faces: "scan.analyze.faces";
    };
    readonly stage: {
      readonly find: "scan.stage.find";
      readonly analyze: "scan.stage.analyze";
      readonly organize: "scan.stage.organize";
    };
    readonly stages_label: "scan.stages_label";
    readonly count: "scan.count";
    readonly time_left_seconds: "scan.time_left_seconds";
    readonly time_left_minutes: "scan.time_left_minutes";
    readonly details: "scan.details";
    readonly added: "scan.added";
    readonly added_plural: "scan.added_plural";
    readonly none_new: "scan.none_new";
    readonly progress_label: "scan.progress_label";
    readonly total: "scan.total";
    readonly total_plural: "scan.total_plural";
    readonly run_in_background: "scan.run_in_background";
  };
  readonly persons: {
    readonly help: "persons.help";
    readonly manage_title: "persons.manage_title";
    readonly merge_suggestions: "persons.merge_suggestions";
    readonly search_placeholder: "persons.search_placeholder";
    readonly clear_search: "persons.clear_search";
    readonly merge_action: "persons.merge_action";
    readonly cancel: "persons.cancel";
    readonly merge_mode: "persons.merge_mode";
    readonly delete_selected: "persons.delete_selected";
    readonly unnamed: "persons.unnamed";
    readonly face_count: "persons.face_count";
    readonly photo_count: "persons.photo_count";
    readonly rename: "persons.rename";
    readonly view_photos: "persons.view_photos";
    readonly delete: "persons.delete";
    readonly no_persons: "persons.no_persons";
    readonly error_loading: "persons.error_loading";
    readonly renamed: "persons.renamed";
    readonly rename_error: "persons.rename_error";
    readonly confirm_delete_title: "persons.confirm_delete_title";
    readonly confirm_delete_message: "persons.confirm_delete_message";
    readonly deleted: "persons.deleted";
    readonly delete_error: "persons.delete_error";
    readonly confirm_batch_delete_title: "persons.confirm_batch_delete_title";
    readonly confirm_batch_delete_message: "persons.confirm_batch_delete_message";
    readonly batch_deleted: "persons.batch_deleted";
    readonly confirm_merge_title: "persons.confirm_merge_title";
    readonly confirm_merge_message: "persons.confirm_merge_message";
    readonly merged: "persons.merged";
    readonly merge_error: "persons.merge_error";
    readonly accept_all: "persons.accept_all";
    readonly merge_into_this: "persons.merge_into_this";
    readonly similarity_match_hint: "persons.similarity_match_hint";
    readonly confirm_merge_all_message: "persons.confirm_merge_all_message";
    readonly accept: "persons.accept";
    readonly no_suggestions: "persons.no_suggestions";
    readonly batch_merged: "persons.batch_merged";
    readonly merged_left_out: "persons.merged_left_out";
    readonly no_photos: "persons.no_photos";
    readonly select_merge_target: "persons.select_merge_target";
    readonly select_merge_target_desc: "persons.select_merge_target_desc";
    readonly similarity_threshold: "persons.similarity_threshold";
    readonly clear_selection: "persons.clear_selection";
    readonly share_link: "persons.share_link";
    readonly link_copied: "persons.link_copied";
    readonly link_copy_error: "persons.link_copy_error";
    readonly sort_count: "persons.sort_count";
    readonly sort_name: "persons.sort_name";
    readonly share: "persons.share";
    readonly share_description: "persons.share_description";
    readonly copy_link: "persons.copy_link";
    readonly generate_link: "persons.generate_link";
    readonly invalid_share_link: "persons.invalid_share_link";
    readonly share_link_error: "persons.share_link_error";
    readonly load_error: "persons.load_error";
    readonly created: "persons.created";
    readonly create_error: "persons.create_error";
    readonly hidden: "persons.hidden";
    readonly hide: "persons.hide";
    readonly unhide: "persons.unhide";
    readonly show_hidden: "persons.show_hidden";
    readonly hidden_done: "persons.hidden_done";
    readonly unhidden_done: "persons.unhidden_done";
    readonly hide_error: "persons.hide_error";
    readonly split: "persons.split";
    readonly split_action: "persons.split_action";
    readonly split_dialog_title: "persons.split_dialog_title";
    readonly split_dialog_desc: "persons.split_dialog_desc";
    readonly split_name_placeholder: "persons.split_name_placeholder";
    readonly split_select_face: "persons.split_select_face";
    readonly no_faces: "persons.no_faces";
    readonly split_done: "persons.split_done";
    readonly split_error: "persons.split_error";
    readonly same_name_title: "persons.same_name_title";
    readonly same_name_message: "persons.same_name_message";
    readonly same_name_merge: "persons.same_name_merge";
    readonly find_more: "persons.find_more";
    readonly find_more_title: "persons.find_more_title";
    readonly find_more_desc: "persons.find_more_desc";
    readonly find_more_select_all: "persons.find_more_select_all";
    readonly find_more_clear: "persons.find_more_clear";
    readonly find_more_select_face_detail: "persons.find_more_select_face_detail";
    readonly find_more_similarity: "persons.find_more_similarity";
    readonly find_more_none: "persons.find_more_none";
    readonly find_more_add: "persons.find_more_add";
    readonly find_more_added: "persons.find_more_added";
    readonly find_more_error: "persons.find_more_error";
    readonly find_more_add_error: "persons.find_more_add_error";
    readonly find_more_no_centroid: "persons.find_more_no_centroid";
    readonly ignored_section: "persons.ignored_section";
    readonly ignored_help: "persons.ignored_help";
    readonly empty_hint: "persons.empty_hint";
    readonly ignored_shown_of: "persons.ignored_shown_of";
    readonly ignored_more_error: "persons.ignored_more_error";
    readonly find_more_too_many_unassigned: "persons.find_more_too_many_unassigned";
    readonly same_name_kept: "persons.same_name_kept";
    readonly same_name_this_group: "persons.same_name_this_group";
    readonly name_suggestion_photos: "persons.name_suggestion_photos";
    readonly name_suggestion_photos_plural: "persons.name_suggestion_photos_plural";
    readonly find_more_owners: "persons.find_more_owners";
    readonly find_more_owner_ungrouped: "persons.find_more_owner_ungrouped";
    readonly find_more_owner_ungrouped_help: "persons.find_more_owner_ungrouped_help";
    readonly find_more_owner_unnamed_group: "persons.find_more_owner_unnamed_group";
    readonly find_more_owner_unnamed_group_help: "persons.find_more_owner_unnamed_group_help";
    readonly find_more_owner_named: "persons.find_more_owner_named";
    readonly find_more_owner_named_help: "persons.find_more_owner_named_help";
    readonly find_more_from: "persons.find_more_from";
    readonly find_more_moves_warning: "persons.find_more_moves_warning";
    readonly find_more_strictness: "persons.find_more_strictness";
    readonly find_more_very_strict: "persons.find_more_very_strict";
    readonly find_more_very_strict_help: "persons.find_more_very_strict_help";
    readonly find_more_strict: "persons.find_more_strict";
    readonly find_more_strict_help: "persons.find_more_strict_help";
    readonly find_more_normal: "persons.find_more_normal";
    readonly find_more_normal_help: "persons.find_more_normal_help";
    readonly find_more_loose: "persons.find_more_loose";
    readonly find_more_loose_help: "persons.find_more_loose_help";
    readonly find_more_very_loose: "persons.find_more_very_loose";
    readonly find_more_very_loose_help: "persons.find_more_very_loose_help";
    readonly find_more_strong: "persons.find_more_strong";
    readonly find_more_strong_help: "persons.find_more_strong_help";
    readonly find_more_possible: "persons.find_more_possible";
    readonly find_more_possible_help: "persons.find_more_possible_help";
    readonly find_more_matches: "persons.find_more_matches";
    readonly find_more_matches_one: "persons.find_more_matches_one";
    readonly find_more_select_strong: "persons.find_more_select_strong";
    readonly find_more_select_strong_help: "persons.find_more_select_strong_help";
    readonly find_more_similar_groups: "persons.find_more_similar_groups";
    readonly find_more_unnamed_group: "persons.find_more_unnamed_group";
    readonly find_more_alike: "persons.find_more_alike";
    readonly find_more_merge_all: "persons.find_more_merge_all";
    readonly find_more_merge_named_title: "persons.find_more_merge_named_title";
    readonly find_more_merge_named_message: "persons.find_more_merge_named_message";
    readonly find_more_merge_takes_name_message: "persons.find_more_merge_takes_name_message";
    readonly find_more_merge_error: "persons.find_more_merge_error";
    readonly find_more_none_closest: "persons.find_more_none_closest";
    readonly find_more_try_loose: "persons.find_more_try_loose";
    readonly find_more_include_named: "persons.find_more_include_named";
    readonly find_more_fallback_ungrouped: "persons.find_more_fallback_ungrouped";
    readonly find_more_fallback_year: "persons.find_more_fallback_year";
    readonly find_more_year: "persons.find_more_year";
    readonly sort_faces: "persons.sort_faces";
    readonly sort_recent: "persons.sort_recent";
    readonly review_queue: {
      readonly matches: "persons.review_queue.matches";
      readonly unassigned: "persons.review_queue.unassigned";
      readonly total: "persons.review_queue.total";
      readonly reload: "persons.review_queue.reload";
      readonly preview: "persons.review_queue.preview";
      readonly preview_plural: "persons.review_queue.preview_plural";
      readonly confirm_title: "persons.review_queue.confirm_title";
      readonly confirm_help: "persons.review_queue.confirm_help";
      readonly confirm: "persons.review_queue.confirm";
      readonly receipt: "persons.review_queue.receipt";
      readonly uncertain: "persons.review_queue.uncertain";
      readonly changed: "persons.review_queue.changed";
      readonly read_error: "persons.review_queue.read_error";
      readonly without_matches: "persons.review_queue.without_matches";
      readonly no_suggestion: "persons.review_queue.no_suggestion";
      readonly group_count: "persons.review_queue.group_count";
      readonly group_count_plural: "persons.review_queue.group_count_plural";
      readonly select_group: "persons.review_queue.select_group";
      readonly choose_for: "persons.review_queue.choose_for";
      readonly face_actions: "persons.review_queue.face_actions";
      readonly open_photo: "persons.review_queue.open_photo";
      readonly choose_person: "persons.review_queue.choose_person";
      readonly skip: "persons.review_queue.skip";
      readonly empty: "persons.review_queue.empty";
      readonly about: "persons.review_queue.about";
      readonly help: "persons.review_queue.help";
      readonly assign_label: "persons.review_queue.assign_label";
      readonly similarity_label: "persons.review_queue.similarity_label";
      readonly model_mismatch: "persons.review_queue.model_mismatch";
      readonly matching_unavailable: "persons.review_queue.matching_unavailable";
      readonly receipt_details: "persons.review_queue.receipt_details";
      readonly already: "persons.review_queue.already";
      readonly missing: "persons.review_queue.missing";
      readonly already_assigned: "persons.review_queue.already_assigned";
      readonly face_changed: "persons.review_queue.face_changed";
      readonly not_person: "persons.review_queue.not_person";
      readonly feedback_saved: "persons.review_queue.feedback_saved";
      readonly feedback_undo: "persons.review_queue.feedback_undo";
      readonly suggestions_skipped: "persons.review_queue.suggestions_skipped";
    };
    readonly face_update: {
      readonly title: "persons.face_update.title";
      readonly scope: "persons.face_update.scope";
      readonly model: "persons.face_update.model";
      readonly start: "persons.face_update.start";
      readonly progress: "persons.face_update.progress";
      readonly counts: "persons.face_update.counts";
      readonly recorded_only: "persons.face_update.recorded_only";
      readonly stop_requested: "persons.face_update.stop_requested";
      readonly stop_confirm: "persons.face_update.stop_confirm";
      readonly stop: "persons.face_update.stop";
      readonly read_status: "persons.face_update.read_status";
      readonly retry_request: "persons.face_update.retry_request";
      readonly refresh: "persons.face_update.refresh";
      readonly recent: "persons.face_update.recent";
      readonly about: "persons.face_update.about";
      readonly help: "persons.face_update.help";
      readonly queued: "persons.face_update.queued";
      readonly running: "persons.face_update.running";
      readonly completed: "persons.face_update.completed";
      readonly partial: "persons.face_update.partial";
      readonly cancelled: "persons.face_update.cancelled";
      readonly failed: "persons.face_update.failed";
      readonly start_unknown: "persons.face_update.start_unknown";
      readonly read_error: "persons.face_update.read_error";
      readonly model_unavailable: "persons.face_update.model_unavailable";
      readonly model_changed: "persons.face_update.model_changed";
      readonly job_error: "persons.face_update.job_error";
      readonly stop_unknown: "persons.face_update.stop_unknown";
      readonly start_refused: "persons.face_update.start_refused";
      readonly redetect_receipt: "persons.face_update.redetect_receipt";
      readonly redetect_counts: "persons.face_update.redetect_counts";
      readonly pending_matches: "persons.face_update.pending_matches";
      readonly repair_matches: "persons.face_update.repair_matches";
      readonly repaired_matches: "persons.face_update.repaired_matches";
      readonly redetect_scope: "persons.face_update.redetect_scope";
      readonly affected: "persons.face_update.affected";
      readonly redetect_warning: "persons.face_update.redetect_warning";
      readonly redetect_start: "persons.face_update.redetect_start";
      readonly more_tools: "persons.face_update.more_tools";
      readonly missing_mode: "persons.face_update.missing_mode";
      readonly review_problems: "persons.face_update.review_problems";
      readonly problems_count: "persons.face_update.problems_count";
      readonly problems_error: "persons.face_update.problems_error";
      readonly problem_changed: "persons.face_update.problem_changed";
      readonly problem_unmatched: "persons.face_update.problem_unmatched";
      readonly problem_identity: "persons.face_update.problem_identity";
      readonly problem_complex: "persons.face_update.problem_complex";
      readonly problem_geometry: "persons.face_update.problem_geometry";
      readonly problem_source: "persons.face_update.problem_source";
      readonly problem_failed: "persons.face_update.problem_failed";
    };
  };
  readonly photo_faces: {
    readonly unassigned_face: "photo_faces.unassigned_face";
    readonly ignore_detection: "photo_faces.ignore_detection";
    readonly detection_ignored: "photo_faces.detection_ignored";
    readonly change_person: "photo_faces.change_person";
    readonly name_face: "photo_faces.name_face";
    readonly name_needs_edition: "photo_faces.name_needs_edition";
    readonly find_more: "photo_faces.find_more";
    readonly not_person: "photo_faces.not_person";
    readonly find_more_group: "photo_faces.find_more_group";
    readonly not_group: "photo_faces.not_group";
    readonly view_photos: "photo_faces.view_photos";
    readonly view_group_photos: "photo_faces.view_group_photos";
    readonly use_picture: "photo_faces.use_picture";
    readonly use_group_picture: "photo_faces.use_group_picture";
    readonly picture_set: "photo_faces.picture_set";
    readonly unassign_error: "photo_faces.unassign_error";
    readonly box_mode_off: "photo_faces.box_mode_off";
    readonly box_mode_hover: "photo_faces.box_mode_hover";
    readonly box_mode_always: "photo_faces.box_mode_always";
  };
  readonly person_selector: {
    readonly create_new: "person_selector.create_new";
    readonly ordering_hint: "person_selector.ordering_hint";
    readonly face_count: "person_selector.face_count";
    readonly face_count_one: "person_selector.face_count_one";
  };
  readonly slideshow: {
    readonly start: "slideshow.start";
    readonly close: "slideshow.close";
    readonly play: "slideshow.play";
    readonly pause: "slideshow.pause";
    readonly next: "slideshow.next";
    readonly prev: "slideshow.prev";
    readonly duration: "slideshow.duration";
    readonly duration_label: "slideshow.duration_label";
    readonly counter: "slideshow.counter";
    readonly fullscreen: "slideshow.fullscreen";
  };
  readonly albums: {
    readonly list_load_error: "albums.list_load_error";
    readonly no_matches: "albums.no_matches";
    readonly no_search_matches: "albums.no_search_matches";
    readonly save_error: "albums.save_error";
    readonly delete_error: "albums.delete_error";
    readonly help: "albums.help";
    readonly title: "albums.title";
    readonly create: "albums.create";
    readonly creation: {
      readonly help: "albums.creation.help";
      readonly manual: "albums.creation.manual";
      readonly smart: "albums.creation.smart";
    };
    readonly empty: "albums.empty";
    readonly name: "albums.name";
    readonly description_label: "albums.description_label";
    readonly add_photos: "albums.add_photos";
    readonly photos_added: "albums.photos_added";
    readonly save_smart: "albums.save_smart";
    readonly save_smart_tooltip: "albums.save_smart_tooltip";
    readonly smart_album: "albums.smart_album";
    readonly smart_tooltip: "albums.smart_tooltip";
    readonly confirm_delete_title: "albums.confirm_delete_title";
    readonly confirm_delete_message: "albums.confirm_delete_message";
    readonly share: "albums.share";
    readonly share_description: "albums.share_description";
    readonly share_link: "albums.share_link";
    readonly link_copied: "albums.link_copied";
    readonly revoke_share: "albums.revoke_share";
    readonly copy_link: "albums.copy_link";
    readonly generate_link: "albums.generate_link";
    readonly photos_count: "albums.photos_count";
    readonly delete: "albums.delete";
    readonly scenes: "albums.scenes";
    readonly cull: "albums.cull";
    readonly edit: "albums.edit";
    readonly search: "albums.search";
    readonly clear_search: "albums.clear_search";
    readonly sort_by: "albums.sort_by";
    readonly sort_recent: "albums.sort_recent";
    readonly sort_name: "albums.sort_name";
    readonly sort_photos: "albums.sort_photos";
    readonly filter_type: "albums.filter_type";
    readonly type_all: "albums.type_all";
    readonly type_manual: "albums.type_manual";
    readonly type_smart: "albums.type_smart";
    readonly invalid_share_link: "albums.invalid_share_link";
    readonly share_link_revoked: "albums.share_link_revoked";
    readonly load_error: "albums.load_error";
    readonly portfolio: "albums.portfolio";
    readonly scoring_context: {
      readonly action: "albums.scoring_context.action";
      readonly dialog_title: "albums.scoring_context.dialog_title";
      readonly description: "albums.scoring_context.description";
      readonly label: "albums.scoring_context.label";
      readonly suggested_hint: "albums.scoring_context.suggested_hint";
      readonly apply_suggestion: "albums.scoring_context.apply_suggestion";
      readonly conflict_warning: "albums.scoring_context.conflict_warning";
      readonly manual_skipped_note: "albums.scoring_context.manual_skipped_note";
      readonly membership_note: "albums.scoring_context.membership_note";
      readonly saved_success: "albums.scoring_context.saved_success";
      readonly cleared_success: "albums.scoring_context.cleared_success";
      readonly clear_button: "albums.scoring_context.clear_button";
      readonly empty_warning: "albums.scoring_context.empty_warning";
      readonly recompute_prompt: "albums.scoring_context.recompute_prompt";
      readonly recompute_button: "albums.scoring_context.recompute_button";
      readonly recompute_skip: "albums.scoring_context.recompute_skip";
      readonly recomputing: "albums.scoring_context.recomputing";
      readonly recompute_done: "albums.scoring_context.recompute_done";
      readonly recompute_failed: "albums.scoring_context.recompute_failed";
      readonly recompute_busy: "albums.scoring_context.recompute_busy";
      readonly close: "albums.scoring_context.close";
    };
    readonly rules: {
      readonly smart: "albums.rules.smart";
      readonly manual: "albums.rules.manual";
      readonly temporary: "albums.rules.temporary";
      readonly saved: "albums.rules.saved";
      readonly working: "albums.rules.working";
      readonly any: "albums.rules.any";
      readonly smart_hint: "albums.rules.smart_hint";
      readonly manual_hint: "albums.rules.manual_hint";
      readonly presentation: "albums.rules.presentation";
      readonly unsupported: "albums.rules.unsupported";
      readonly invalid: "albums.rules.invalid";
      readonly reset: "albums.rules.reset";
      readonly preview: "albums.rules.preview";
      readonly confirm: "albums.rules.confirm";
      readonly save: "albums.rules.save";
      readonly conflict: "albums.rules.conflict";
      readonly success: "albums.rules.success";
      readonly failed: "albums.rules.failed";
      readonly uncertain: "albums.rules.uncertain";
      readonly reload: "albums.rules.reload";
      readonly person_fallback: "albums.rules.person_fallback";
    };
    readonly recipient_policy: "albums.recipient_policy";
    readonly share_smart_scope: "albums.share_smart_scope";
    readonly share_manual_scope: "albums.share_manual_scope";
    readonly share_access_policy: "albums.share_access_policy";
    readonly share_proofing_on: "albums.share_proofing_on";
    readonly share_proofing_off: "albums.share_proofing_off";
    readonly share_data_disclosure: "albums.share_data_disclosure";
    readonly share_metadata_disclosure: "albums.share_metadata_disclosure";
    readonly share_private_exclusions: "albums.share_private_exclusions";
    readonly open_recipient_view: "albums.open_recipient_view";
    readonly share_operation_error: "albums.share_operation_error";
    readonly reload_recipient_policy: "albums.reload_recipient_policy";
  };
  readonly critique: {
    readonly overlay_show: "critique.overlay_show";
    readonly overlay_hide: "critique.overlay_hide";
    readonly overlay_error: "critique.overlay_error";
    readonly title: "critique.title";
    readonly close: "critique.close";
    readonly category_reason: "critique.category_reason";
    readonly breakdown: "critique.breakdown";
    readonly metric: "critique.metric";
    readonly value: "critique.value";
    readonly weight: "critique.weight";
    readonly contribution_label: "critique.contribution_label";
    readonly strengths: "critique.strengths";
    readonly weaknesses: "critique.weaknesses";
    readonly suggestions: "critique.suggestions";
    readonly distortions: "critique.distortions";
    readonly vlm_title: "critique.vlm_title";
    readonly vlm_loading: "critique.vlm_loading";
    readonly vlm_refresh: "critique.vlm_refresh";
    readonly error_fallback: "critique.error_fallback";
    readonly metrics: {
      readonly aesthetic: "critique.metrics.aesthetic";
      readonly tech_sharpness: "critique.metrics.tech_sharpness";
      readonly face_quality: "critique.metrics.face_quality";
      readonly eye_sharpness: "critique.metrics.eye_sharpness";
      readonly face_sharpness: "critique.metrics.face_sharpness";
      readonly comp_score: "critique.metrics.comp_score";
      readonly exposure_score: "critique.metrics.exposure_score";
      readonly color_score: "critique.metrics.color_score";
      readonly contrast_score: "critique.metrics.contrast_score";
      readonly isolation_bonus: "critique.metrics.isolation_bonus";
      readonly noise_sigma: "critique.metrics.noise_sigma";
      readonly dynamic_range_stops: "critique.metrics.dynamic_range_stops";
      readonly leading_lines_score: "critique.metrics.leading_lines_score";
      readonly power_point_score: "critique.metrics.power_point_score";
      readonly aesthetic_iaa: "critique.metrics.aesthetic_iaa";
      readonly face_quality_iqa: "critique.metrics.face_quality_iqa";
      readonly liqe_score: "critique.metrics.liqe_score";
      readonly subject_sharpness: "critique.metrics.subject_sharpness";
      readonly subject_prominence: "critique.metrics.subject_prominence";
      readonly subject_placement: "critique.metrics.subject_placement";
      readonly bg_separation: "critique.metrics.bg_separation";
      readonly mean_saturation: "critique.metrics.mean_saturation";
      readonly mean_luminance: "critique.metrics.mean_luminance";
      readonly form_symmetry: "critique.metrics.form_symmetry";
      readonly form_balance: "critique.metrics.form_balance";
      readonly form_edge_entropy: "critique.metrics.form_edge_entropy";
      readonly form_fractal: "critique.metrics.form_fractal";
      readonly color_harmony: "critique.metrics.color_harmony";
      readonly aesthetic_v25: "critique.metrics.aesthetic_v25";
      readonly qrealign_score: "critique.metrics.qrealign_score";
      readonly deqa_score: "critique.metrics.deqa_score";
    };
    readonly suggestion: {
      readonly aesthetic: "critique.suggestion.aesthetic";
      readonly tech_sharpness: "critique.suggestion.tech_sharpness";
      readonly face_quality: "critique.suggestion.face_quality";
      readonly eye_sharpness: "critique.suggestion.eye_sharpness";
      readonly face_sharpness: "critique.suggestion.face_sharpness";
      readonly comp_score: "critique.suggestion.comp_score";
      readonly exposure_score: "critique.suggestion.exposure_score";
      readonly color_score: "critique.suggestion.color_score";
      readonly contrast_score: "critique.suggestion.contrast_score";
      readonly noise_sigma: "critique.suggestion.noise_sigma";
      readonly dynamic_range_stops: "critique.suggestion.dynamic_range_stops";
      readonly leading_lines_score: "critique.suggestion.leading_lines_score";
      readonly subject_sharpness: "critique.suggestion.subject_sharpness";
      readonly subject_prominence: "critique.suggestion.subject_prominence";
      readonly bg_separation: "critique.suggestion.bg_separation";
      readonly liqe_score: "critique.suggestion.liqe_score";
      readonly isolation_bonus: "critique.suggestion.isolation_bonus";
      readonly form_symmetry: "critique.suggestion.form_symmetry";
      readonly form_balance: "critique.suggestion.form_balance";
      readonly form_edge_entropy: "critique.suggestion.form_edge_entropy";
      readonly form_fractal: "critique.suggestion.form_fractal";
      readonly color_harmony: "critique.suggestion.color_harmony";
    };
    readonly distortion: {
      readonly motion_blur: "critique.distortion.motion_blur";
      readonly defocus_blur: "critique.distortion.defocus_blur";
      readonly white_noise: "critique.distortion.white_noise";
      readonly impulse_noise: "critique.distortion.impulse_noise";
      readonly jpeg_artifacts: "critique.distortion.jpeg_artifacts";
      readonly oversharpening: "critique.distortion.oversharpening";
      readonly low_contrast: "critique.distortion.low_contrast";
      readonly overexposure: "critique.distortion.overexposure";
      readonly underexposure: "critique.distortion.underexposure";
      readonly color_cast: "critique.distortion.color_cast";
      readonly oversaturation: "critique.distortion.oversaturation";
      readonly desaturation: "critique.distortion.desaturation";
      readonly banding: "critique.distortion.banding";
      readonly pixelation: "critique.distortion.pixelation";
      readonly haze: "critique.distortion.haze";
      readonly chromatic_aberration: "critique.distortion.chromatic_aberration";
    };
    readonly skin_cast: {
      readonly green: "critique.skin_cast.green";
      readonly magenta: "critique.skin_cast.magenta";
      readonly blue: "critique.skin_cast.blue";
      readonly yellow: "critique.skin_cast.yellow";
    };
    readonly reason: {
      readonly default: "critique.reason.default";
      readonly classified_as: "critique.reason.classified_as";
      readonly matched_generic: "critique.reason.matched_generic";
      readonly face_ratio: "critique.reason.face_ratio";
      readonly face_count: "critique.reason.face_count";
      readonly monochrome: "critique.reason.monochrome";
      readonly silhouette: "critique.reason.silhouette";
      readonly tags: "critique.reason.tags";
      readonly luminance: "critique.reason.luminance";
      readonly long_exposure: "critique.reason.long_exposure";
      readonly rejected_header: "critique.reason.rejected_header";
      readonly mismatch: {
        readonly required_tags: "critique.reason.mismatch.required_tags";
        readonly excluded_tags: "critique.reason.mismatch.excluded_tags";
        readonly has_face: "critique.reason.mismatch.has_face";
        readonly has_face_false: "critique.reason.mismatch.has_face_false";
        readonly is_monochrome: "critique.reason.mismatch.is_monochrome";
        readonly is_monochrome_false: "critique.reason.mismatch.is_monochrome_false";
        readonly is_silhouette: "critique.reason.mismatch.is_silhouette";
        readonly is_silhouette_false: "critique.reason.mismatch.is_silhouette_false";
        readonly is_group_portrait: "critique.reason.mismatch.is_group_portrait";
        readonly is_group_portrait_false: "critique.reason.mismatch.is_group_portrait_false";
        readonly face_ratio_min: "critique.reason.mismatch.face_ratio_min";
        readonly face_ratio_max: "critique.reason.mismatch.face_ratio_max";
        readonly face_count_min: "critique.reason.mismatch.face_count_min";
        readonly face_count_max: "critique.reason.mismatch.face_count_max";
        readonly luminance_min: "critique.reason.mismatch.luminance_min";
        readonly luminance_max: "critique.reason.mismatch.luminance_max";
        readonly shutter_speed_min: "critique.reason.mismatch.shutter_speed_min";
        readonly shutter_speed_max: "critique.reason.mismatch.shutter_speed_max";
        readonly iso_min: "critique.reason.mismatch.iso_min";
        readonly iso_max: "critique.reason.mismatch.iso_max";
        readonly focal_length_min: "critique.reason.mismatch.focal_length_min";
        readonly focal_length_max: "critique.reason.mismatch.focal_length_max";
        readonly f_stop_min: "critique.reason.mismatch.f_stop_min";
        readonly f_stop_max: "critique.reason.mismatch.f_stop_max";
        readonly no_value: "critique.reason.mismatch.no_value";
      };
      readonly override: "critique.reason.override";
    };
    readonly penalty: {
      readonly blink: "critique.penalty.blink";
      readonly skin_tone: "critique.penalty.skin_tone";
    };
    readonly current_formula: "critique.current_formula";
    readonly stored_score: "critique.stored_score";
    readonly calculation_note: "critique.calculation_note";
    readonly adjustments: "critique.adjustments";
    readonly different_score: "critique.different_score";
    readonly calculation_unavailable: "critique.calculation_unavailable";
    readonly advisories: "critique.advisories";
    readonly cached_commentary: "critique.cached_commentary";
    readonly stored_unavailable: "critique.stored_unavailable";
    readonly stored_state: {
      readonly missing: "critique.stored_state.missing";
      readonly invalid: "critique.stored_state.invalid";
    };
    readonly unavailable_reason: {
      readonly missing_scoring_inputs: "critique.unavailable_reason.missing_scoring_inputs";
      readonly normalization_snapshot_unavailable: "critique.unavailable_reason.normalization_snapshot_unavailable";
      readonly invalid_scoring_inputs: "critique.unavailable_reason.invalid_scoring_inputs";
    };
    readonly normalization_basis: {
      readonly persisted_percentiles: "critique.normalization_basis.persisted_percentiles";
      readonly stored_metrics: "critique.normalization_basis.stored_metrics";
    };
    readonly generate_action: "critique.generate_action";
    readonly translate_action: "critique.translate_action";
    readonly breakdown_note: "critique.breakdown_note";
  };
  readonly culling: {
    readonly compare: {
      readonly single: "culling.compare.single";
      readonly "2up": "culling.compare.2up";
      readonly "4up": "culling.compare.4up";
    };
    readonly title: "culling.title";
    readonly exclude_rejected: "culling.exclude_rejected";
    readonly no_bursts: "culling.no_bursts";
    readonly group_progress: "culling.group_progress";
    readonly confirm: "culling.confirm";
    readonly skip: "culling.skip";
    readonly auto_select_all: "culling.auto_select_all";
    readonly keep_required: "culling.keep_required";
    readonly confirm_tooltip: "culling.confirm_tooltip";
    readonly skip_tooltip: "culling.skip_tooltip";
    readonly auto_select_all_tooltip: "culling.auto_select_all_tooltip";
    readonly confirmed: "culling.confirmed";
    readonly previous: "culling.previous";
    readonly next: "culling.next";
    readonly error_loading: "culling.error_loading";
    readonly error_confirming: "culling.error_confirming";
    readonly error_auto_select: "culling.error_auto_select";
    readonly assistant_changed: "culling.assistant_changed";
    readonly burst_groups: "culling.burst_groups";
    readonly similar_groups: "culling.similar_groups";
    readonly similarity_threshold: "culling.similarity_threshold";
    readonly burst_help: "culling.burst_help";
    readonly similar_help: "culling.similar_help";
    readonly help_text: "culling.help_text";
    readonly type_burst: "culling.type_burst";
    readonly type_similar: "culling.type_similar";
    readonly confirm_all: "culling.confirm_all";
    readonly confirmed_badge: "culling.confirmed_badge";
    readonly photos: "culling.photos";
    readonly photos_shown_of: "culling.photos_shown_of";
    readonly threshold_hint: "culling.threshold_hint";
    readonly threshold: "culling.threshold";
    readonly load_more: "culling.load_more";
    readonly view_detail: "culling.view_detail";
    readonly cancel_pass: "culling.cancel_pass";
    readonly cancel_restore: "culling.cancel_restore";
    readonly darkroom: "culling.darkroom";
    readonly all_categories: "culling.all_categories";
    readonly filter_category: "culling.filter_category";
    readonly sort: {
      readonly label: "culling.sort.label";
      readonly easiest: "culling.sort.easiest";
      readonly redundant: "culling.sort.redundant";
      readonly best: "culling.sort.best";
      readonly recent: "culling.sort.recent";
      readonly needs_comparisons: "culling.sort.needs_comparisons";
      readonly chronological: "culling.sort.chronological";
      readonly ascending: "culling.sort.ascending";
      readonly descending: "culling.sort.descending";
      readonly tooltip: "culling.sort.tooltip";
    };
    readonly weight_remaining: "culling.weight_remaining";
    readonly weight_ready: "culling.weight_ready";
    readonly weight_remaining_tooltip: "culling.weight_remaining_tooltip";
    readonly weight_ready_tooltip: "culling.weight_ready_tooltip";
    readonly strictness: "culling.strictness";
    readonly strictness_tooltip: "culling.strictness_tooltip";
    readonly profiles: {
      readonly custom: "culling.profiles.custom";
      readonly balanced: "culling.profiles.balanced";
      readonly wedding: "culling.profiles.wedding";
      readonly sports: "culling.profiles.sports";
      readonly concert: "culling.profiles.concert";
      readonly wildlife: "culling.profiles.wildlife";
    };
    readonly auto_cull: {
      readonly button: "culling.auto_cull.button";
      readonly tooltip: "culling.auto_cull.tooltip";
      readonly title: "culling.auto_cull.title";
      readonly updating: "culling.auto_cull.updating";
      readonly summary: "culling.auto_cull.summary";
      readonly highlights_name: "culling.auto_cull.highlights_name";
      readonly trim_brackets: "culling.auto_cull.trim_brackets";
      readonly trim_brackets_hint: "culling.auto_cull.trim_brackets_hint";
      readonly trim_brackets_none: "culling.auto_cull.trim_brackets_none";
      readonly apply: "culling.auto_cull.apply";
      readonly applied: "culling.auto_cull.applied";
      readonly error: "culling.auto_cull.error";
      readonly empty: "culling.auto_cull.empty";
      readonly suggested: "culling.auto_cull.suggested";
      readonly suggested_tooltip: "culling.auto_cull.suggested_tooltip";
      readonly preview_updated: "culling.auto_cull.preview_updated";
      readonly policy_label: "culling.auto_cull.policy_label";
      readonly preserve: "culling.auto_cull.preserve";
      readonly replace: "culling.auto_cull.replace";
      readonly policy_help: "culling.auto_cull.policy_help";
      readonly existing_summary: "culling.auto_cull.existing_summary";
      readonly consequences: "culling.auto_cull.consequences";
      readonly existing_overflow: "culling.auto_cull.existing_overflow";
      readonly group_plan: "culling.auto_cull.group_plan";
      readonly group_existing: "culling.auto_cull.group_existing";
      readonly unchanged: "culling.auto_cull.unchanged";
      readonly highlights_option: "culling.auto_cull.highlights_option";
      readonly preview_changed: "culling.auto_cull.preview_changed";
      readonly apply_uncertain: "culling.auto_cull.apply_uncertain";
      readonly refresh_preview: "culling.auto_cull.refresh_preview";
    };
    readonly exit_scene: "culling.exit_scene";
    readonly scene_complete: "culling.scene_complete";
    readonly next_scene: "culling.next_scene";
    readonly last_scene: "culling.last_scene";
    readonly scope: "culling.scope";
    readonly scope_whole_library: "culling.scope_whole_library";
    readonly scope_whole_album: "culling.scope_whole_album";
    readonly date_range: {
      readonly label: "culling.date_range.label";
      readonly last_7_days: "culling.date_range.last_7_days";
      readonly last_30_days: "culling.date_range.last_30_days";
      readonly this_year: "culling.date_range.this_year";
      readonly last_year: "culling.date_range.last_year";
      readonly custom: "culling.date_range.custom";
      readonly all_dates: "culling.date_range.all_dates";
      readonly start: "culling.date_range.start";
      readonly end: "culling.date_range.end";
      readonly empty: "culling.date_range.empty";
      readonly plan_empty: "culling.date_range.plan_empty";
    };
    readonly loupe: "culling.loupe";
    readonly loupe_hint: "culling.loupe_hint";
    readonly darkroom_loupe: "culling.darkroom_loupe";
    readonly darkroom_loupe_hint: "culling.darkroom_loupe_hint";
    readonly my_taste_trained: "culling.my_taste_trained";
    readonly my_taste_learning: "culling.my_taste_learning";
    readonly my_taste_tooltip: "culling.my_taste_tooltip";
    readonly face_grid_title: "culling.face_grid_title";
    readonly face_badge_expression: "culling.face_badge_expression";
    readonly face_eyes_min: "culling.face_eyes_min";
    readonly face_eyes_min_tooltip: "culling.face_eyes_min_tooltip";
    readonly face_smile_min: "culling.face_smile_min";
    readonly face_smile_min_tooltip: "culling.face_smile_min_tooltip";
    readonly face_size: "culling.face_size";
    readonly face_size_tooltip: "culling.face_size_tooltip";
    readonly subject_grid_title: "culling.subject_grid_title";
    readonly subject_sharpness: "culling.subject_sharpness";
    readonly key_person: "culling.key_person";
    readonly key_person_tooltip: "culling.key_person_tooltip";
    readonly reason: {
      readonly best: "culling.reason.best";
      readonly eyes_closed: "culling.reason.eyes_closed";
      readonly soft: "culling.reason.soft";
      readonly expression: "culling.reason.expression";
      readonly lower_aesthetic: "culling.reason.lower_aesthetic";
      readonly lower_overall: "culling.reason.lower_overall";
      readonly near_duplicate: "culling.reason.near_duplicate";
      readonly better_shot: "culling.reason.better_shot";
    };
    readonly lightbox: {
      readonly navigate: "culling.lightbox.navigate";
      readonly keep: "culling.lightbox.keep";
      readonly reject: "culling.lightbox.reject";
      readonly kept: "culling.lightbox.kept";
      readonly rejected: "culling.lightbox.rejected";
      readonly undecided: "culling.lightbox.undecided";
    };
    readonly swipe: {
      readonly keep: "culling.swipe.keep";
      readonly reject: "culling.swipe.reject";
      readonly hint: "culling.swipe.hint";
      readonly hint_dismiss: "culling.swipe.hint_dismiss";
      readonly kept: "culling.swipe.kept";
      readonly rejected: "culling.swipe.rejected";
    };
    readonly shortcuts: {
      readonly page_title: "culling.shortcuts.page_title";
      readonly darkroom_title: "culling.shortcuts.darkroom_title";
      readonly select: "culling.shortcuts.select";
      readonly open: "culling.shortcuts.open";
      readonly navigate: "culling.shortcuts.navigate";
      readonly keep: "culling.shortcuts.keep";
      readonly reject: "culling.shortcuts.reject";
      readonly confirm_next: "culling.shortcuts.confirm_next";
      readonly zoom: "culling.shortcuts.zoom";
      readonly peaking: "culling.shortcuts.peaking";
      readonly grid: "culling.shortcuts.grid";
      readonly close: "culling.shortcuts.close";
    };
    readonly lookalike: {
      readonly alike: "culling.lookalike.alike";
      readonly same_content: "culling.lookalike.same_content";
      readonly apart_seconds: "culling.lookalike.apart_seconds";
      readonly apart_minutes: "culling.lookalike.apart_minutes";
      readonly apart_hours: "culling.lookalike.apart_hours";
      readonly apart_days: "culling.lookalike.apart_days";
      readonly same_camera: "culling.lookalike.same_camera";
      readonly kept_earlier: "culling.lookalike.kept_earlier";
    };
    readonly group_by: {
      readonly label: "culling.group_by.label";
      readonly all: "culling.group_by.all";
      readonly bursts: "culling.group_by.bursts";
      readonly similar: "culling.group_by.similar";
      readonly lookalikes: "culling.group_by.lookalikes";
      readonly scenes: "culling.group_by.scenes";
      readonly brackets: "culling.group_by.brackets";
      readonly panoramas: "culling.group_by.panoramas";
      readonly hdr_panoramas: "culling.group_by.hdr_panoramas";
      readonly tooltip: "culling.group_by.tooltip";
    };
    readonly darkroom_tooltip: "culling.darkroom_tooltip";
    readonly cull_style: {
      readonly tooltip: "culling.cull_style.tooltip";
      readonly loading: "culling.cull_style.loading";
      readonly error: "culling.cull_style.error";
    };
    readonly peaking: {
      readonly label: "culling.peaking.label";
      readonly tooltip: "culling.peaking.tooltip";
      readonly help: "culling.peaking.help";
    };
    readonly legend: {
      readonly label: "culling.legend.label";
      readonly tooltip: "culling.legend.tooltip";
    };
    readonly grid: {
      readonly label: "culling.grid.label";
      readonly tooltip: "culling.grid.tooltip";
      readonly off: "culling.grid.off";
      readonly thirds: "culling.grid.thirds";
      readonly golden: "culling.grid.golden";
    };
    readonly bracket: {
      readonly label: "culling.bracket.label";
      readonly hint: "culling.bracket.hint";
      readonly correct_tooltip: "culling.bracket.correct_tooltip";
      readonly mark_action: "culling.bracket.mark_action";
      readonly not_a_ladder: "culling.bracket.not_a_ladder";
    };
    readonly panorama: {
      readonly label: "culling.panorama.label";
      readonly hdr_label: "culling.panorama.hdr_label";
      readonly hint: "culling.panorama.hint";
      readonly correct: "culling.panorama.correct";
      readonly correct_tooltip: "culling.panorama.correct_tooltip";
      readonly not_a_panorama: "culling.panorama.not_a_panorama";
      readonly relabel_plain: "culling.panorama.relabel_plain";
      readonly relabel_hdr: "culling.panorama.relabel_hdr";
      readonly clear_correction: "culling.panorama.clear_correction";
      readonly pending: "culling.panorama.pending";
      readonly pending_tooltip: "culling.panorama.pending_tooltip";
      readonly corrected: "culling.panorama.corrected";
      readonly correction_failed: "culling.panorama.correction_failed";
      readonly rerun_banner: "culling.panorama.rerun_banner";
      readonly rerun_running: "culling.panorama.rerun_running";
      readonly rerun_done: "culling.panorama.rerun_done";
      readonly rerun_failed: "culling.panorama.rerun_failed";
      readonly rerun_unknown: "culling.panorama.rerun_unknown";
      readonly rerun_busy: "culling.panorama.rerun_busy";
    };
    readonly group_reason: {
      readonly burst: "culling.group_reason.burst";
      readonly burst_seconds: "culling.group_reason.burst_seconds";
      readonly burst_minutes: "culling.group_reason.burst_minutes";
      readonly similar_percent: "culling.group_reason.similar_percent";
      readonly photo_count: "culling.group_reason.photo_count";
      readonly bracket_span: "culling.group_reason.bracket_span";
      readonly frame_count: "culling.group_reason.frame_count";
      readonly moment: "culling.group_reason.moment";
    };
    readonly plan: {
      readonly banner: "culling.plan.banner";
      readonly exit: "culling.plan.exit";
      readonly suggestion: "culling.plan.suggestion";
      readonly differs: "culling.plan.differs";
      readonly accepted: "culling.plan.accepted";
      readonly suggest_keep: "culling.plan.suggest_keep";
      readonly suggest_reject: "culling.plan.suggest_reject";
      readonly accept_keep: "culling.plan.accept_keep";
      readonly accept_reject: "culling.plan.accept_reject";
      readonly oversize: "culling.plan.oversize";
      readonly out_of_date: "culling.plan.out_of_date";
      readonly replan_flips_dropped: "culling.plan.replan_flips_dropped";
    };
    readonly stack_group: "culling.stack_group";
    readonly comparison: {
      readonly choose_pane: "culling.comparison.choose_pane";
      readonly assign_hint: "culling.comparison.assign_hint";
      readonly assign_photo: "culling.comparison.assign_photo";
    };
    readonly workspace: {
      readonly clean: "culling.workspace.clean";
      readonly filmstrip: "culling.workspace.filmstrip";
      readonly closeups: "culling.workspace.closeups";
      readonly link: "culling.workspace.link";
      readonly reject_all: "culling.workspace.reject_all";
      readonly reject_all_title: "culling.workspace.reject_all_title";
      readonly reject_all_body: "culling.workspace.reject_all_body";
      readonly restore: "culling.workspace.restore";
      readonly reject_sequence_title: "culling.workspace.reject_sequence_title";
      readonly reject_sequence_body: "culling.workspace.reject_sequence_body";
      readonly reject_sequence_confirm: "culling.workspace.reject_sequence_confirm";
    };
    readonly error_external_changes: "culling.error_external_changes";
  };
  readonly scenes: {
    readonly title: "scenes.title";
    readonly subtitle: "scenes.subtitle";
    readonly empty: "scenes.empty";
    readonly photos: "scenes.photos";
    readonly cull_this_scene: "scenes.cull_this_scene";
    readonly album: "scenes.album";
    readonly whole_library: "scenes.whole_library";
    readonly loupe: "scenes.loupe";
    readonly loupe_hint: "scenes.loupe_hint";
    readonly best: "scenes.best";
    readonly load_more: "scenes.load_more";
    readonly load_error: "scenes.load_error";
  };
  readonly common: {
    readonly dismiss: "common.dismiss";
  };
  readonly memories: {
    readonly title: "memories.title";
    readonly tooltip: "memories.tooltip";
    readonly empty: "memories.empty";
    readonly years_ago: "memories.years_ago";
    readonly years_ago_plural: "memories.years_ago_plural";
    readonly no_memories: "memories.no_memories";
    readonly photos_count: "memories.photos_count";
  };
  readonly caption: {
    readonly title: "caption.title";
    readonly generate: "caption.generate";
    readonly generating: "caption.generating";
    readonly unavailable: "caption.unavailable";
  };
  readonly timeline: {
    readonly help: "timeline.help";
    readonly title: "timeline.title";
    readonly empty: "timeline.empty";
    readonly years_title: "timeline.years_title";
    readonly months_title: "timeline.months_title";
    readonly all_years: "timeline.all_years";
    readonly no_photos_month: "timeline.no_photos_month";
    readonly photos_count: "timeline.photos_count";
    readonly scope_help: "timeline.scope_help";
    readonly open_range: "timeline.open_range";
    readonly empty_range: "timeline.empty_range";
    readonly all_dates: "timeline.all_dates";
    readonly photo_feed: "timeline.photo_feed";
    readonly calendar: "timeline.calendar";
    readonly jump_month: "timeline.jump_month";
    readonly newest_first: "timeline.newest_first";
    readonly oldest_first: "timeline.oldest_first";
    readonly view_day: "timeline.view_day";
    readonly preview_count: "timeline.preview_count";
    readonly load_failed: "timeline.load_failed";
    readonly retry: "timeline.retry";
    readonly log_scale: "timeline.log_scale";
    readonly density_years: "timeline.density_years";
    readonly density_months: "timeline.density_months";
    readonly density_days: "timeline.density_days";
    readonly period_count: "timeline.period_count";
    readonly density_keyboard: "timeline.density_keyboard";
    readonly density_unit: "timeline.density_unit";
    readonly density_weeks: "timeline.density_weeks";
    readonly dates: "timeline.dates";
    readonly density_show: "timeline.density_show";
    readonly density_hide: "timeline.density_hide";
    readonly range_draft: "timeline.range_draft";
    readonly density_days_short: "timeline.density_days_short";
    readonly density_months_short: "timeline.density_months_short";
    readonly density_weeks_short: "timeline.density_weeks_short";
    readonly scrub_hint: "timeline.scrub_hint";
    readonly scrub_range_hint: "timeline.scrub_range_hint";
  };
  readonly folders: {
    readonly help: "folders.help";
    readonly title: "folders.title";
    readonly empty: "folders.empty";
    readonly root: "folders.root";
    readonly photos_count: "folders.photos_count";
    readonly find_folder: "folders.find_folder";
    readonly filter_gallery: "folders.filter_gallery";
    readonly scope_label: "folders.scope_label";
    readonly scope_clear: "folders.scope_clear";
    readonly load_error: {
      readonly message: "folders.load_error.message";
    };
  };
  readonly albums_sharing: {
    readonly share: "albums_sharing.share";
    readonly copy_link: "albums_sharing.copy_link";
    readonly link_copied: "albums_sharing.link_copied";
    readonly revoke_share: "albums_sharing.revoke_share";
    readonly shared_album: "albums_sharing.shared_album";
    readonly invalid_link: "albums_sharing.invalid_link";
  };
  readonly auto_albums: {
    readonly auto_generate: "auto_albums.auto_generate";
    readonly auto_generate_confirm: "auto_albums.auto_generate_confirm";
    readonly auto_generating: "auto_albums.auto_generating";
    readonly auto_generated: "auto_albums.auto_generated";
    readonly error_generating: "auto_albums.error_generating";
    readonly settings_title: "auto_albums.settings_title";
    readonly min_photos: "auto_albums.min_photos";
    readonly time_gap: "auto_albums.time_gap";
    readonly embedding_threshold: "auto_albums.embedding_threshold";
  };
  readonly tag_names: {
    readonly painting: "tag_names.painting";
    readonly statue: "tag_names.statue";
    readonly drawing: "tag_names.drawing";
    readonly cartoon: "tag_names.cartoon";
    readonly anime: "tag_names.anime";
    readonly stars: "tag_names.stars";
    readonly milky_way: "tag_names.milky_way";
    readonly galaxy: "tag_names.galaxy";
    readonly nebula: "tag_names.nebula";
    readonly astrophotography: "tag_names.astrophotography";
    readonly pedestrian: "tag_names.pedestrian";
    readonly documentary: "tag_names.documentary";
    readonly urban_culture: "tag_names.urban_culture";
    readonly insect: "tag_names.insect";
    readonly butterfly: "tag_names.butterfly";
    readonly flower: "tag_names.flower";
    readonly dewdrop: "tag_names.dewdrop";
    readonly crystal: "tag_names.crystal";
    readonly texture_macro: "tag_names.texture_macro";
    readonly pollen: "tag_names.pollen";
    readonly animal: "tag_names.animal";
    readonly bird: "tag_names.bird";
    readonly marine: "tag_names.marine";
    readonly reptile: "tag_names.reptile";
    readonly primate: "tag_names.primate";
    readonly motion: "tag_names.motion";
    readonly athlete: "tag_names.athlete";
    readonly competition: "tag_names.competition";
    readonly action_sport: "tag_names.action_sport";
    readonly dance: "tag_names.dance";
    readonly building: "tag_names.building";
    readonly interior: "tag_names.interior";
    readonly historic: "tag_names.historic";
    readonly modern_arch: "tag_names.modern_arch";
    readonly bridge: "tag_names.bridge";
    readonly city: "tag_names.city";
    readonly texture: "tag_names.texture";
    readonly mural: "tag_names.mural";
    readonly city_lights: "tag_names.city_lights";
    readonly moonlight: "tag_names.moonlight";
    readonly neon: "tag_names.neon";
    readonly fog: "tag_names.fog";
    readonly rain: "tag_names.rain";
    readonly snow: "tag_names.snow";
    readonly storm: "tag_names.storm";
    readonly mountain: "tag_names.mountain";
    readonly beach: "tag_names.beach";
    readonly forest: "tag_names.forest";
    readonly sunset: "tag_names.sunset";
    readonly water: "tag_names.water";
    readonly sky: "tag_names.sky";
    readonly reflection: "tag_names.reflection";
    readonly sunrise: "tag_names.sunrise";
    readonly valley: "tag_names.valley";
    readonly meadow: "tag_names.meadow";
    readonly waterfall: "tag_names.waterfall";
    readonly glacier: "tag_names.glacier";
    readonly bokeh: "tag_names.bokeh";
    readonly surreal: "tag_names.surreal";
    readonly flat_lay: "tag_names.flat_lay";
    readonly portrait_tag: "tag_names.portrait_tag";
    readonly wedding: "tag_names.wedding";
  };
  readonly capsules: {
    readonly title: "capsules.title";
    readonly intro: "capsules.intro";
    readonly empty: "capsules.empty";
    readonly loading: "capsules.loading";
    readonly journey_title: "capsules.journey_title";
    readonly faces_of_title: "capsules.faces_of_title";
    readonly seasonal_title: "capsules.seasonal_title";
    readonly golden_title: "capsules.golden_title";
    readonly color_story_title: "capsules.color_story_title";
    readonly this_week_title: "capsules.this_week_title";
    readonly season_spring: "capsules.season_spring";
    readonly season_summer: "capsules.season_summer";
    readonly season_autumn: "capsules.season_autumn";
    readonly season_winter: "capsules.season_winter";
    readonly time_golden_morning: "capsules.time_golden_morning";
    readonly time_morning: "capsules.time_morning";
    readonly time_midday: "capsules.time_midday";
    readonly time_afternoon: "capsules.time_afternoon";
    readonly time_golden_evening: "capsules.time_golden_evening";
    readonly time_night: "capsules.time_night";
    readonly mood_vibrant: "capsules.mood_vibrant";
    readonly mood_muted: "capsules.mood_muted";
    readonly visual_story: "capsules.visual_story";
    readonly focal_ultra_wide: "capsules.focal_ultra_wide";
    readonly focal_wide: "capsules.focal_wide";
    readonly focal_standard: "capsules.focal_standard";
    readonly focal_portrait: "capsules.focal_portrait";
    readonly focal_telephoto: "capsules.focal_telephoto";
    readonly focal_super_telephoto: "capsules.focal_super_telephoto";
    readonly photos_count: "capsules.photos_count";
    readonly play: "capsules.play";
    readonly next_capsule: "capsules.next_capsule";
    readonly type_journey: "capsules.type_journey";
    readonly type_faces_of: "capsules.type_faces_of";
    readonly type_seasonal: "capsules.type_seasonal";
    readonly type_golden: "capsules.type_golden";
    readonly type_color_story: "capsules.type_color_story";
    readonly type_this_week: "capsules.type_this_week";
    readonly monthly_title: "capsules.monthly_title";
    readonly yearly_title: "capsules.yearly_title";
    readonly camera_title: "capsules.camera_title";
    readonly tag_title: "capsules.tag_title";
    readonly type_monthly: "capsules.type_monthly";
    readonly type_yearly: "capsules.type_yearly";
    readonly type_camera: "capsules.type_camera";
    readonly type_tag_collection: "capsules.type_tag_collection";
    readonly lens_title: "capsules.lens_title";
    readonly camera_lens_title: "capsules.camera_lens_title";
    readonly day_of_week_title: "capsules.day_of_week_title";
    readonly week_title: "capsules.week_title";
    readonly person_year_title: "capsules.person_year_title";
    readonly type_lens: "capsules.type_lens";
    readonly type_camera_lens: "capsules.type_camera_lens";
    readonly type_day_of_week: "capsules.type_day_of_week";
    readonly type_week_of_year: "capsules.type_week_of_year";
    readonly type_person_year: "capsules.type_person_year";
    readonly tag_year_title: "capsules.tag_year_title";
    readonly camera_year_title: "capsules.camera_year_title";
    readonly type_tag_year: "capsules.type_tag_year";
    readonly type_camera_year: "capsules.type_camera_year";
    readonly person_lens_title: "capsules.person_lens_title";
    readonly location_title: "capsules.location_title";
    readonly best_aesthetic_title: "capsules.best_aesthetic_title";
    readonly best_iaa_title: "capsules.best_iaa_title";
    readonly best_composition_title: "capsules.best_composition_title";
    readonly best_sharpness_title: "capsules.best_sharpness_title";
    readonly cross_title: "capsules.cross_title";
    readonly score_per_dim_title: "capsules.score_per_dim_title";
    readonly person_pair_title: "capsules.person_pair_title";
    readonly best_face_quality_title: "capsules.best_face_quality_title";
    readonly save_as_album: "capsules.save_as_album";
    readonly saved_as_album: "capsules.saved_as_album";
    readonly load_error: "capsules.load_error";
    readonly seeded_time_title: "capsules.seeded_time_title";
    readonly seeded_similar_title: "capsules.seeded_similar_title";
    readonly seeded_person_title: "capsules.seeded_person_title";
    readonly seeded_tag_title: "capsules.seeded_tag_title";
    readonly seeded_location_title: "capsules.seeded_location_title";
    readonly seeded_location_place_title: "capsules.seeded_location_place_title";
    readonly seeded_mood_title: "capsules.seeded_mood_title";
    readonly progress_title: "capsules.progress_title";
    readonly color_palette_title: "capsules.color_palette_title";
    readonly rare_pair_title: "capsules.rare_pair_title";
    readonly date_from: "capsules.date_from";
    readonly date_to: "capsules.date_to";
    readonly type_location: "capsules.type_location";
    readonly type_person_pair: "capsules.type_person_pair";
    readonly type_seeded: "capsules.type_seeded";
    readonly type_progress: "capsules.type_progress";
    readonly type_color_palette: "capsules.type_color_palette";
    readonly type_rare_pair: "capsules.type_rare_pair";
    readonly type_year: "capsules.type_year";
    readonly type_month: "capsules.type_month";
    readonly type_week: "capsules.type_week";
    readonly type_tag: "capsules.type_tag";
    readonly type_score_aesthetic: "capsules.type_score_aesthetic";
    readonly type_score_iaa: "capsules.type_score_iaa";
    readonly type_score_composition: "capsules.type_score_composition";
    readonly type_score_sharpness: "capsules.type_score_sharpness";
    readonly type_score_face_quality: "capsules.type_score_face_quality";
    readonly type_camera_month: "capsules.type_camera_month";
    readonly type_lens_year: "capsules.type_lens_year";
    readonly type_lens_month: "capsules.type_lens_month";
    readonly type_tag_month: "capsules.type_tag_month";
    readonly type_person_month: "capsules.type_person_month";
    readonly type_person_lens: "capsules.type_person_lens";
    readonly type_person_camera: "capsules.type_person_camera";
    readonly type_person_tag: "capsules.type_person_tag";
    readonly type_score_aesthetic_person: "capsules.type_score_aesthetic_person";
    readonly type_score_aesthetic_camera: "capsules.type_score_aesthetic_camera";
    readonly type_score_aesthetic_year: "capsules.type_score_aesthetic_year";
    readonly type_score_aesthetic_lens: "capsules.type_score_aesthetic_lens";
    readonly type_score_iaa_person: "capsules.type_score_iaa_person";
    readonly type_score_composition_person: "capsules.type_score_composition_person";
    readonly type_score_composition_camera: "capsules.type_score_composition_camera";
    readonly type_score_sharpness_camera: "capsules.type_score_sharpness_camera";
    readonly type_score_sharpness_lens: "capsules.type_score_sharpness_lens";
    readonly type_score_face_quality_person: "capsules.type_score_face_quality_person";
    readonly journey_title_destination: "capsules.journey_title_destination";
    readonly composition_title: "capsules.composition_title";
    readonly focal_range_title: "capsules.focal_range_title";
    readonly category_title: "capsules.category_title";
    readonly time_of_day_title: "capsules.time_of_day_title";
    readonly star_rating_title: "capsules.star_rating_title";
    readonly type_composition: "capsules.type_composition";
    readonly type_focal_range: "capsules.type_focal_range";
    readonly type_category: "capsules.type_category";
    readonly type_time_of_day: "capsules.type_time_of_day";
    readonly type_star_rating: "capsules.type_star_rating";
    readonly type_composition_camera: "capsules.type_composition_camera";
    readonly type_composition_year: "capsules.type_composition_year";
    readonly type_focal_range_category: "capsules.type_focal_range_category";
    readonly type_focal_range_year: "capsules.type_focal_range_year";
    readonly type_category_year: "capsules.type_category_year";
    readonly type_category_camera: "capsules.type_category_camera";
    readonly favorites_year_title: "capsules.favorites_year_title";
    readonly favorites_season_title: "capsules.favorites_season_title";
    readonly type_favorites: "capsules.type_favorites";
    readonly regenerate: "capsules.regenerate";
  };
  readonly map: {
    readonly help: "map.help";
    readonly title: "map.title";
    readonly no_gps: "map.no_gps";
    readonly tiles_unavailable: "map.tiles_unavailable";
    readonly photos_count: "map.photos_count";
    readonly cluster_photos: "map.cluster_photos";
    readonly score: "map.score";
    readonly date_from: "map.date_from";
    readonly date_to: "map.date_to";
    readonly no_gps_title: "map.no_gps_title";
    readonly no_gps_folder_title: "map.no_gps_folder_title";
    readonly no_gps_hint: "map.no_gps_hint";
    readonly basemap: "map.basemap";
    readonly basemap_osm: "map.basemap_osm";
    readonly basemap_custom: "map.basemap_custom";
    readonly load_failed: "map.load_failed";
  };
  readonly photo_detail: {
    readonly actual_pixels: "photo_detail.actual_pixels";
    readonly file_shown: "photo_detail.file_shown";
    readonly retry_face_boxes: "photo_detail.retry_face_boxes";
    readonly retry_object_boxes: "photo_detail.retry_object_boxes";
    readonly copy_image: "photo_detail.copy_image";
    readonly copy_image_done: "photo_detail.copy_image_done";
    readonly copy_image_failed: "photo_detail.copy_image_failed";
    readonly inspection: {
      readonly title: "photo_detail.inspection.title";
      readonly help: "photo_detail.inspection.help";
    };
    readonly collection: {
      readonly previous: "photo_detail.collection.previous";
      readonly next: "photo_detail.collection.next";
      readonly title: "photo_detail.collection.title";
      readonly position: "photo_detail.collection.position";
      readonly show: "photo_detail.collection.show";
      readonly hide: "photo_detail.collection.hide";
      readonly resize: "photo_detail.collection.resize";
      readonly loaded: "photo_detail.collection.loaded";
      readonly more: "photo_detail.collection.more";
      readonly previous_loaded: "photo_detail.collection.previous_loaded";
      readonly next_loaded: "photo_detail.collection.next_loaded";
    };
    readonly back: "photo_detail.back";
    readonly download: "photo_detail.download";
    readonly downloading: "photo_detail.downloading";
    readonly edit_location: "photo_detail.edit_location";
    readonly add_location: "photo_detail.add_location";
    readonly gps_click_to_place: "photo_detail.gps_click_to_place";
    readonly gps_clear: "photo_detail.gps_clear";
    readonly caption: "photo_detail.caption";
    readonly no_caption: "photo_detail.no_caption";
    readonly persons: "photo_detail.persons";
    readonly quality: "photo_detail.quality";
    readonly composition: "photo_detail.composition";
    readonly saliency: "photo_detail.saliency";
    readonly technical: "photo_detail.technical";
    readonly exif: "photo_detail.exif";
    readonly tags: "photo_detail.tags";
    readonly rating: "photo_detail.rating";
    readonly generate_caption: "photo_detail.generate_caption";
    readonly edit_caption: "photo_detail.edit_caption";
    readonly caption_edit_title: "photo_detail.caption_edit_title";
    readonly caption_error: "photo_detail.caption_error";
    readonly translating_caption: "photo_detail.translating_caption";
    readonly location: "photo_detail.location";
    readonly social_crop: "photo_detail.social_crop";
    readonly set: {
      readonly ev_span: "photo_detail.set.ev_span";
      readonly kind_duplicate: "photo_detail.set.kind_duplicate";
      readonly open_in_gallery: "photo_detail.set.open_in_gallery";
      readonly files_count: "photo_detail.set.files_count";
      readonly files_count_plural: "photo_detail.set.files_count_plural";
      readonly count_help: "photo_detail.set.count_help";
      readonly member_position: "photo_detail.set.member_position";
    };
    readonly ai_edit: {
      readonly badge: "photo_detail.ai_edit.badge";
      readonly badge_short: "photo_detail.ai_edit.badge_short";
    };
    readonly made_from: {
      readonly sources: "photo_detail.made_from.sources";
      readonly sources_plural: "photo_detail.made_from.sources_plural";
      readonly used_in: "photo_detail.made_from.used_in";
      readonly used_in_plural: "photo_detail.made_from.used_in_plural";
    };
    readonly delete: {
      readonly button_label: "photo_detail.delete.button_label";
      readonly confirm_title: "photo_detail.delete.confirm_title";
      readonly confirm_body: "photo_detail.delete.confirm_body";
      readonly confirm_body_with_companion: "photo_detail.delete.confirm_body_with_companion";
      readonly confirm_body_with_siblings: "photo_detail.delete.confirm_body_with_siblings";
      readonly confirm_body_bracket_refused: "photo_detail.delete.confirm_body_bracket_refused";
      readonly include_companions: "photo_detail.delete.include_companions";
      readonly include_siblings: "photo_detail.delete.include_siblings";
      readonly success: "photo_detail.delete.success";
      readonly error: "photo_detail.delete.error";
    };
    readonly gps: {
      readonly online_query: "photo_detail.gps.online_query";
      readonly online_notice: "photo_detail.gps.online_notice";
      readonly osm_attribution: "photo_detail.gps.osm_attribution";
      readonly opens_new_tab: "photo_detail.gps.opens_new_tab";
      readonly online_search: "photo_detail.gps.online_search";
      readonly online_disabled: "photo_detail.gps.online_disabled";
      readonly online_loading: "photo_detail.gps.online_loading";
      readonly online_empty: "photo_detail.gps.online_empty";
      readonly online_results: "photo_detail.gps.online_results";
      readonly online_results_plural: "photo_detail.gps.online_results_plural";
      readonly online_results_label: "photo_detail.gps.online_results_label";
      readonly online_error: "photo_detail.gps.online_error";
      readonly preview_hint: "photo_detail.gps.preview_hint";
      readonly search: "photo_detail.gps.search";
      readonly loading: "photo_detail.gps.loading";
      readonly retry: "photo_detail.gps.retry";
      readonly saved: "photo_detail.gps.saved";
      readonly name: "photo_detail.gps.name";
      readonly rename: "photo_detail.gps.rename";
      readonly delete: "photo_detail.gps.delete";
      readonly no_places: "photo_detail.gps.no_places";
      readonly recent: "photo_detail.gps.recent";
      readonly map_unavailable: "photo_detail.gps.map_unavailable";
      readonly latitude: "photo_detail.gps.latitude";
      readonly longitude: "photo_detail.gps.longitude";
      readonly invalid_coordinates: "photo_detail.gps.invalid_coordinates";
      readonly save_place: "photo_detail.gps.save_place";
      readonly updating: "photo_detail.gps.updating";
      readonly load_error: "photo_detail.gps.load_error";
      readonly place_error: "photo_detail.gps.place_error";
      readonly save_error: "photo_detail.gps.save_error";
      readonly use_file_location: "photo_detail.gps.use_file_location";
      readonly batch_title: "photo_detail.gps.batch_title";
      readonly only_missing: "photo_detail.gps.only_missing";
      readonly preview_batch: "photo_detail.gps.preview_batch";
      readonly batch_preview: "photo_detail.gps.batch_preview";
      readonly batch_preview_plural: "photo_detail.gps.batch_preview_plural";
      readonly batch_applied: "photo_detail.gps.batch_applied";
      readonly batch_applied_plural: "photo_detail.gps.batch_applied_plural";
      readonly batch_error: "photo_detail.gps.batch_error";
      readonly batch_limit: "photo_detail.gps.batch_limit";
      readonly batch_hint: "photo_detail.gps.batch_hint";
      readonly maps_link: "photo_detail.gps.maps_link";
      readonly maps_go: "photo_detail.gps.maps_go";
      readonly maps_hint: "photo_detail.gps.maps_hint";
      readonly maps_resolving: "photo_detail.gps.maps_resolving";
      readonly maps_moved: "photo_detail.gps.maps_moved";
      readonly maps_unrecognized: "photo_detail.gps.maps_unrecognized";
      readonly maps_unreachable: "photo_detail.gps.maps_unreachable";
      readonly maps_pick: "photo_detail.gps.maps_pick";
      readonly osm_pick: "photo_detail.gps.osm_pick";
    };
    readonly distribution: {
      readonly scope: "photo_detail.distribution.scope";
      readonly library: "photo_detail.distribution.library";
      readonly category: "photo_detail.distribution.category";
      readonly open: "photo_detail.distribution.open";
      readonly scoped_range: "photo_detail.distribution.scoped_range";
      readonly scoped_top_in_range: "photo_detail.distribution.scoped_top_in_range";
      readonly top: "photo_detail.distribution.top";
      readonly range: "photo_detail.distribution.range";
      readonly top_in_range: "photo_detail.distribution.top_in_range";
    };
    readonly assessment: {
      readonly title: "photo_detail.assessment.title";
      readonly score: "photo_detail.assessment.score";
      readonly measurements: "photo_detail.assessment.measurements";
      readonly explanation: "photo_detail.assessment.explanation";
      readonly unavailable: "photo_detail.assessment.unavailable";
      readonly unavailable_help: "photo_detail.assessment.unavailable_help";
      readonly group_pick: "photo_detail.assessment.group_pick";
      readonly group_pick_help: "photo_detail.assessment.group_pick_help";
      readonly help: "photo_detail.assessment.help";
      readonly not_applicable: "photo_detail.assessment.not_applicable";
      readonly face_iqa_declined_help: "photo_detail.assessment.face_iqa_declined_help";
    };
    readonly rendition: {
      readonly edited: "photo_detail.rendition.edited";
      readonly pending: "photo_detail.rendition.pending";
      readonly attempt_failed: "photo_detail.rendition.attempt_failed";
      readonly note: "photo_detail.rendition.note";
      readonly base_render: "photo_detail.rendition.base_render";
      readonly edited_failed: "photo_detail.rendition.edited_failed";
      readonly source_failed: "photo_detail.rendition.source_failed";
      readonly show_info: "photo_detail.rendition.show_info";
    };
    readonly remove_catalog: {
      readonly title: "photo_detail.remove_catalog.title";
      readonly action: "photo_detail.remove_catalog.action";
      readonly confirm: "photo_detail.remove_catalog.confirm";
      readonly result: "photo_detail.remove_catalog.result";
      readonly bracket_refused: "photo_detail.remove_catalog.bracket_refused";
      readonly confirm_plural: "photo_detail.remove_catalog.confirm_plural";
      readonly result_plural: "photo_detail.remove_catalog.result_plural";
    };
    readonly analysis: "photo_detail.analysis";
    readonly details: "photo_detail.details";
    readonly unassigned_faces: "photo_detail.unassigned_faces";
    readonly tag_refine_collection: "photo_detail.tag_refine_collection";
    readonly tag_search_library: "photo_detail.tag_search_library";
    readonly add_caption: "photo_detail.add_caption";
    readonly capture_settings: "photo_detail.capture_settings";
    readonly labelled_value: "photo_detail.labelled_value";
  };
  readonly manual_tags: {
    readonly batch: {
      readonly target: "manual_tags.batch.target";
      readonly ownership: "manual_tags.batch.ownership";
      readonly view_scope: "manual_tags.batch.view_scope";
      readonly explicit_scope: "manual_tags.batch.explicit_scope";
      readonly more: "manual_tags.batch.more";
      readonly observed: "manual_tags.batch.observed";
      readonly complete: "manual_tags.batch.complete";
      readonly sample: "manual_tags.batch.sample";
      readonly preview: "manual_tags.batch.preview";
      readonly add_preview: "manual_tags.batch.add_preview";
      readonly remove_preview: "manual_tags.batch.remove_preview";
      readonly progress: "manual_tags.batch.progress";
      readonly uncertain: "manual_tags.batch.uncertain";
      readonly edit: "manual_tags.batch.edit";
      readonly saving: "manual_tags.batch.saving";
      readonly retry: "manual_tags.batch.retry";
      readonly tag_list: "manual_tags.batch.tag_list";
      readonly tag_list_hint: "manual_tags.batch.tag_list_hint";
      readonly replace: "manual_tags.batch.replace";
      readonly clear: "manual_tags.batch.clear";
      readonly replace_preview: "manual_tags.batch.replace_preview";
      readonly clear_preview: "manual_tags.batch.clear_preview";
      readonly replace_boundary: "manual_tags.batch.replace_boundary";
      readonly recheck: "manual_tags.batch.recheck";
      readonly captured_view_scope: "manual_tags.batch.captured_view_scope";
      readonly applied: "manual_tags.batch.applied";
      readonly applied_plural: "manual_tags.batch.applied_plural";
      readonly empty_state: "manual_tags.batch.empty_state";
    };
    readonly title: "manual_tags.title";
    readonly tag_label: "manual_tags.tag_label";
    readonly hint: "manual_tags.hint";
    readonly add: "manual_tags.add";
    readonly add_action: "manual_tags.add_action";
    readonly remove_action: "manual_tags.remove_action";
    readonly remove_tag: "manual_tags.remove_tag";
    readonly manual: "manual_tags.manual";
    readonly error: "manual_tags.error";
    readonly already_present: "manual_tags.already_present";
  };
  readonly album_tags: {
    readonly group: "album_tags.group";
    readonly content_group: "album_tags.content_group";
    readonly label: "album_tags.label";
    readonly set_label: "album_tags.set_label";
    readonly photographer_label: "album_tags.photographer_label";
    readonly mark_hint: "album_tags.mark_hint";
    readonly mark_preview: "album_tags.mark_preview";
    readonly unmark_preview: "album_tags.unmark_preview";
    readonly mark_only: "album_tags.mark_only";
    readonly mark_updated: "album_tags.mark_updated";
    readonly ai_name: "album_tags.ai_name";
    readonly added: "album_tags.added";
  };
  readonly photo: {
    readonly category_override: {
      readonly menu_tooltip: "photo.category_override.menu_tooltip";
      readonly set_action: "photo.category_override.set_action";
      readonly clear_action: "photo.category_override.clear_action";
      readonly dialog_title: "photo.category_override.dialog_title";
      readonly label: "photo.category_override.label";
      readonly success: "photo.category_override.success";
      readonly cleared: "photo.category_override.cleared";
      readonly explainer_toggle: "photo.category_override.explainer_toggle";
      readonly target_category_label: "photo.category_override.target_category_label";
      readonly target_category_hint: "photo.category_override.target_category_hint";
    };
  };
  readonly download: {
    readonly type_original: "download.type_original";
    readonly type_raw: "download.type_raw";
  };
  readonly export: {
    readonly action: "export.action";
    readonly title: "export.title";
    readonly description: "export.description";
    readonly mode_sidecars: "export.mode_sidecars";
    readonly mode_copy: "export.mode_copy";
    readonly mode_symlink: "export.mode_symlink";
    readonly overwrite: "export.overwrite";
    readonly overwrite_hint: "export.overwrite_hint";
    readonly target_dir: "export.target_dir";
    readonly running: "export.running";
    readonly done: "export.done";
    readonly failed: "export.failed";
    readonly lightroom: {
      readonly title: "export.lightroom.title";
      readonly description: "export.lightroom.description";
      readonly download: "export.lightroom.download";
      readonly downloading: "export.lightroom.downloading";
      readonly pending_corrections: "export.lightroom.pending_corrections";
      readonly download_failed: "export.lightroom.download_failed";
      readonly import: "export.lightroom.import";
      readonly importing: "export.lightroom.importing";
      readonly invalid_json: "export.lightroom.invalid_json";
      readonly imported: "export.lightroom.imported";
      readonly import_failed: "export.lightroom.import_failed";
    };
    readonly jobs: {
      readonly running: "export.jobs.running";
      readonly completed: "export.jobs.completed";
      readonly cancelled: "export.jobs.cancelled";
      readonly failed: "export.jobs.failed";
      readonly interrupted: "export.jobs.interrupted";
      readonly progress: "export.jobs.progress";
      readonly counts: "export.jobs.counts";
      readonly close: "export.jobs.close";
      readonly close_hint: "export.jobs.close_hint";
      readonly cancel: "export.jobs.cancel";
      readonly cancelling: "export.jobs.cancelling";
      readonly cancel_hint: "export.jobs.cancel_hint";
      readonly retry: "export.jobs.retry";
      readonly retry_hint: "export.jobs.retry_hint";
      readonly refresh: "export.jobs.refresh";
      readonly recent: "export.jobs.recent";
      readonly none: "export.jobs.none";
      readonly read_failed: "export.jobs.read_failed";
      readonly errors: {
        readonly metadata_repair: "export.jobs.errors.metadata_repair";
        readonly metadata_repair_photo: "export.jobs.errors.metadata_repair_photo";
        readonly write_failed: "export.jobs.errors.write_failed";
        readonly exiftool_upgrade: "export.jobs.errors.exiftool_upgrade";
        readonly stopped: "export.jobs.errors.stopped";
        readonly preview_changed: "export.jobs.errors.preview_changed";
        readonly unrestorable_date: "export.jobs.errors.unrestorable_date";
      };
      readonly partial: "export.jobs.partial";
      readonly workspace_title: "export.jobs.workspace_title";
      readonly workspace_hint: "export.jobs.workspace_hint";
      readonly receipt_id: "export.jobs.receipt_id";
      readonly validating: "export.jobs.validating";
    };
    readonly preview: {
      readonly companions: "export.preview.companions";
      readonly help: "export.preview.help";
      readonly guarantees: "export.preview.guarantees";
      readonly title: "export.preview.title";
      readonly summary: "export.preview.summary";
      readonly unavailable: "export.preview.unavailable";
      readonly existing: "export.preview.existing";
      readonly unchanged: "export.preview.unchanged";
      readonly unchanged_note: "export.preview.unchanged_note";
      readonly companion: "export.preview.companion";
      readonly metadata: "export.preview.metadata";
      readonly rating: "export.preview.rating";
      readonly decision: "export.preview.decision";
      readonly keywords: "export.preview.keywords";
      readonly faces: "export.preview.faces";
      readonly faces_omitted: "export.preview.faces_omitted";
      readonly previous: "export.preview.previous";
      readonly next: "export.preview.next";
      readonly uncertain: "export.preview.uncertain";
      readonly check_receipt: "export.preview.check_receipt";
      readonly change: "export.preview.change";
      readonly confirm: "export.preview.confirm";
      readonly action: "export.preview.action";
      readonly color_label: "export.preview.color_label";
      readonly hierarchical_keywords: "export.preview.hierarchical_keywords";
    };
  };
  readonly undo: {
    readonly action: "undo.action";
    readonly restored: "undo.restored";
    readonly restore_failed: "undo.restore_failed";
    readonly history_undone: "undo.history_undone";
    readonly history_redone: "undo.history_redone";
    readonly history_nothing_to_undo: "undo.history_nothing_to_undo";
    readonly history_nothing_to_redo: "undo.history_nothing_to_redo";
    readonly history_undo_unknown: "undo.history_undo_unknown";
    readonly history_redo_unknown: "undo.history_redo_unknown";
    readonly history_more: "undo.history_more";
    readonly history_show: "undo.history_show";
  };
  readonly cull: {
    readonly file_preview: {
      readonly title: "cull.file_preview.title";
      readonly help: "cull.file_preview.help";
      readonly back: "cull.file_preview.back";
      readonly unavailable: "cull.file_preview.unavailable";
      readonly enlarge: "cull.file_preview.enlarge";
      readonly pages: "cull.file_preview.pages";
      readonly previous: "cull.file_preview.previous";
      readonly next: "cull.file_preview.next";
      readonly range: "cull.file_preview.range";
      readonly trash: "cull.file_preview.trash";
      readonly trash_one: "cull.file_preview.trash_one";
      readonly undo_reject: "cull.file_preview.undo_reject";
      readonly undo_reject_label: "cull.file_preview.undo_reject_label";
      readonly undone: "cull.file_preview.undone";
      readonly undo_failed: "cull.file_preview.undo_failed";
      readonly companions_one: "cull.file_preview.companions_one";
      readonly companions: "cull.file_preview.companions";
      readonly stat_photos: "cull.file_preview.stat_photos";
      readonly stat_files: "cull.file_preview.stat_files";
      readonly stat_size: "cull.file_preview.stat_size";
      readonly position: "cull.file_preview.position";
      readonly previous_photo: "cull.file_preview.previous_photo";
      readonly next_photo: "cull.file_preview.next_photo";
      readonly reject_again: "cull.file_preview.reject_again";
    };
    readonly action: "cull.action";
    readonly title: "cull.title";
    readonly selected: "cull.selected";
    readonly copy_keeps: "cull.copy_keeps";
    readonly move_rejects: "cull.move_rejects";
    readonly trash_all_rejects: "cull.trash_all_rejects";
    readonly all_rejects_scope: "cull.all_rejects_scope";
    readonly all_rejects_limit: "cull.all_rejects_limit";
    readonly trash_rejects: "cull.trash_rejects";
    readonly trash_disabled: "cull.trash_disabled";
    readonly trash_missing_pkg: "cull.trash_missing_pkg";
    readonly target_dir: "cull.target_dir";
    readonly include_companions: "cull.include_companions";
    readonly include_sequence_siblings: "cull.include_sequence_siblings";
    readonly excluded_by_state: "cull.excluded_by_state";
    readonly sequence_siblings: "cull.sequence_siblings";
    readonly nothing_matched: "cull.nothing_matched";
    readonly preview: "cull.preview";
    readonly apply: "cull.apply";
    readonly cancel: "cull.cancel";
    readonly partial_error: "cull.partial_error";
    readonly done: "cull.done";
    readonly error: "cull.error";
    readonly delete_action: "cull.delete_action";
    readonly delete_confirm_title: "cull.delete_confirm_title";
    readonly delete_confirm_body: "cull.delete_confirm_body";
    readonly delete_partial_result: "cull.delete_partial_result";
    readonly delete_failed: "cull.delete_failed";
    readonly delete_disabled_view_scope_tooltip: "cull.delete_disabled_view_scope_tooltip";
    readonly remove_missing_rows: "cull.remove_missing_rows";
    readonly preview_error: "cull.preview_error";
    readonly gone: {
      readonly title: "cull.gone.title";
      readonly help: "cull.gone.help";
      readonly mark: "cull.gone.mark";
      readonly marked_one: "cull.gone.marked_one";
      readonly marked: "cull.gone.marked";
      readonly failed: "cull.gone.failed";
      readonly unconfirmed_one: "cull.gone.unconfirmed_one";
      readonly unconfirmed: "cull.gone.unconfirmed";
    };
    readonly open_gallery: "cull.open_gallery";
  };
  readonly shortcuts: {
    readonly title: "shortcuts.title";
    readonly navigate: "shortcuts.navigate";
    readonly navigate_set: "shortcuts.navigate_set";
    readonly open_detail: "shortcuts.open_detail";
    readonly toggle_select: "shortcuts.toggle_select";
    readonly select_all: "shortcuts.select_all";
    readonly clear_selection: "shortcuts.clear_selection";
    readonly context_menu: "shortcuts.context_menu";
    readonly show_help: "shortcuts.show_help";
    readonly close: "shortcuts.close";
    readonly section_gallery: "shortcuts.section_gallery";
    readonly section_detail: "shortcuts.section_detail";
    readonly section_comparison: "shortcuts.section_comparison";
    readonly section_global: "shortcuts.section_global";
    readonly section_slideshow: "shortcuts.section_slideshow";
    readonly play_pause: "shortcuts.play_pause";
    readonly rate: "shortcuts.rate";
    readonly reject: "shortcuts.reject";
    readonly favorite: "shortcuts.favorite";
    readonly focus_search: "shortcuts.focus_search";
    readonly toggle_filters: "shortcuts.toggle_filters";
    readonly toggle_layout: "shortcuts.toggle_layout";
    readonly comp_left_wins: "shortcuts.comp_left_wins";
    readonly comp_right_wins: "shortcuts.comp_right_wins";
    readonly keymap_hint: "shortcuts.keymap_hint";
    readonly press_key: "shortcuts.press_key";
    readonly reset_keys: "shortcuts.reset_keys";
    readonly key_in_use: "shortcuts.key_in_use";
    readonly key_reserved: "shortcuts.key_reserved";
    readonly stack: "shortcuts.stack";
    readonly quick_stack: "shortcuts.quick_stack";
    readonly actual_pixels: "shortcuts.actual_pixels";
    readonly undo: "shortcuts.undo";
    readonly redo: "shortcuts.redo";
    readonly unassigned: "shortcuts.unassigned";
    readonly keymap_title: "shortcuts.keymap_title";
    readonly group_select: "shortcuts.group_select";
    readonly details_panel: "shortcuts.details_panel";
    readonly tooltip_place: "shortcuts.tooltip_place";
    readonly hide_bursts: "shortcuts.hide_bursts";
    readonly show_hidden: "shortcuts.show_hidden";
    readonly face_boxes: "shortcuts.face_boxes";
    readonly swap_edit: "shortcuts.swap_edit";
    readonly set_previous: "shortcuts.set_previous";
    readonly set_next: "shortcuts.set_next";
    readonly go_to: "shortcuts.go_to";
    readonly extend_selection: "shortcuts.extend_selection";
    readonly page_move: "shortcuts.page_move";
    readonly palette: "shortcuts.palette";
    readonly palette_empty: "shortcuts.palette_empty";
    readonly results: "shortcuts.results";
    readonly results_plural: "shortcuts.results_plural";
    readonly global_note: "shortcuts.global_note";
    readonly with_key: "shortcuts.with_key";
  };
  readonly pwa: {
    readonly update_available: "pwa.update_available";
    readonly reload: "pwa.reload";
  };
  readonly moments: {
    readonly uncertain: "moments.uncertain";
  };
  readonly proofing: {
    readonly load_error: "proofing.load_error";
    readonly client_picks: "proofing.client_picks";
    readonly no_picks: "proofing.no_picks";
    readonly picks_count: "proofing.picks_count";
    readonly picks_count_plural: "proofing.picks_count_plural";
    readonly pick: "proofing.pick";
    readonly unpick: "proofing.unpick";
    readonly comment: "proofing.comment";
    readonly comment_placeholder: "proofing.comment_placeholder";
    readonly pin_prompt: "proofing.pin_prompt";
    readonly pin_label: "proofing.pin_label";
    readonly pin_invalid: "proofing.pin_invalid";
    readonly name_prompt: "proofing.name_prompt";
    readonly name_label: "proofing.name_label";
    readonly start: "proofing.start";
    readonly skip: "proofing.skip";
    readonly save_error: "proofing.save_error";
  };
  readonly junk: {
    readonly help: "junk.help";
    readonly empty: "junk.empty";
    readonly empty_command_hint: "junk.empty_command_hint";
    readonly all_kinds: "junk.all_kinds";
    readonly keep: "junk.keep";
    readonly keep_hint: "junk.keep_hint";
    readonly reject: "junk.reject";
    readonly reject_hint: "junk.reject_hint";
    readonly reject_explanation: "junk.reject_explanation";
    readonly reject_all: "junk.reject_all";
    readonly confirm_reject_all_title: "junk.confirm_reject_all_title";
    readonly confirm_reject_all_message: "junk.confirm_reject_all_message";
    readonly kept: "junk.kept";
    readonly rejected: "junk.rejected";
    readonly rejected_bulk: "junk.rejected_bulk";
    readonly load_more: "junk.load_more";
    readonly load_error: "junk.load_error";
    readonly decision_error: "junk.decision_error";
    readonly kinds: {
      readonly screenshot: "junk.kinds.screenshot";
      readonly document: "junk.kinds.document";
      readonly receipt: "junk.kinds.receipt";
      readonly meme: "junk.kinds.meme";
      readonly slide: "junk.kinds.slide";
    };
    readonly candidates: "junk.candidates";
    readonly candidates_plural: "junk.candidates_plural";
    readonly empty_kind: "junk.empty_kind";
  };
  readonly social_export: {
    readonly presets: {
      readonly square: "social_export.presets.square";
      readonly portrait_4x5: "social_export.presets.portrait_4x5";
      readonly story_9x16: "social_export.presets.story_9x16";
    };
    readonly source: {
      readonly saliency: "social_export.source.saliency";
      readonly faces: "social_export.source.faces";
      readonly center: "social_export.source.center";
    };
  };
  readonly portfolio: {
    readonly title: "portfolio.title";
    readonly description: "portfolio.description";
    readonly gallery_title: "portfolio.gallery_title";
    readonly target_dir: "portfolio.target_dir";
    readonly include_captions: "portfolio.include_captions";
    readonly export: "portfolio.export";
    readonly cancel: "portfolio.cancel";
    readonly done: "portfolio.done";
    readonly error: "portfolio.error";
  };
  readonly updates: {
    readonly available: "updates.available";
    readonly view: "updates.view";
  };
  readonly panorama: {
    readonly settings: {
      readonly tab_label: "panorama.settings.tab_label";
      readonly intro: "panorama.settings.intro";
      readonly enabled: "panorama.settings.enabled";
      readonly min_frames: "panorama.settings.min_frames";
      readonly min_frames_hint: "panorama.settings.min_frames_hint";
      readonly min_drift: "panorama.settings.min_drift";
      readonly min_drift_hint: "panorama.settings.min_drift_hint";
      readonly max_gap_seconds: "panorama.settings.max_gap_seconds";
      readonly max_gap_hint: "panorama.settings.max_gap_hint";
      readonly hdr_span: "panorama.settings.hdr_span";
      readonly hdr_span_hint: "panorama.settings.hdr_span_hint";
      readonly save: "panorama.settings.save";
      readonly redetect: "panorama.settings.redetect";
      readonly redetect_tooltip: "panorama.settings.redetect_tooltip";
      readonly saved: "panorama.settings.saved";
      readonly save_failed: "panorama.settings.save_failed";
      readonly redetect_started: "panorama.settings.redetect_started";
      readonly redetect_failed: "panorama.settings.redetect_failed";
    };
  };
  readonly histogram: {
    readonly mode: {
      readonly label: "histogram.mode.label";
      readonly luminance: "histogram.mode.luminance";
      readonly rgb: "histogram.mode.rgb";
      readonly red: "histogram.mode.red";
      readonly green: "histogram.mode.green";
      readonly blue: "histogram.mode.blue";
    };
    readonly clipping: {
      readonly shadow: "histogram.clipping.shadow";
      readonly highlight: "histogram.clipping.highlight";
    };
    readonly provenance: {
      readonly stored: "histogram.provenance.stored";
      readonly thumbnail: "histogram.provenance.thumbnail";
      readonly note: "histogram.provenance.note";
    };
    readonly unavailable: "histogram.unavailable";
    readonly retry: "histogram.retry";
  };
  readonly manual_faces: {
    readonly same_person_overlap: "manual_faces.same_person_overlap";
    readonly title: "manual_faces.title";
    readonly instructions: "manual_faces.instructions";
    readonly unavailable: "manual_faces.unavailable";
    readonly preview: "manual_faces.preview";
    readonly coordinates: "manual_faces.coordinates";
    readonly choose_person: "manual_faces.choose_person";
    readonly remark: "manual_faces.remark";
    readonly add: "manual_faces.add";
    readonly saved: "manual_faces.saved";
    readonly unnamed: "manual_faces.unnamed";
    readonly needs_review: "manual_faces.needs_review";
    readonly edit: "manual_faces.edit";
    readonly remove: "manual_faces.remove";
    readonly empty: "manual_faces.empty";
    readonly close: "manual_faces.close";
    readonly left: "manual_faces.left";
    readonly top: "manual_faces.top";
    readonly right: "manual_faces.right";
    readonly bottom: "manual_faces.bottom";
    readonly save_failed: "manual_faces.save_failed";
    readonly reload: "manual_faces.reload";
    readonly refresh_failed: "manual_faces.refresh_failed";
    readonly detected_overlap: "manual_faces.detected_overlap";
    readonly mark_kind: "manual_faces.mark_kind";
    readonly kind_face: "manual_faces.kind_face";
    readonly kind_object: "manual_faces.kind_object";
    readonly object_instructions: "manual_faces.object_instructions";
    readonly object_label: "manual_faces.object_label";
    readonly object_placeholder: "manual_faces.object_placeholder";
    readonly objects: "manual_faces.objects";
    readonly objects_empty: "manual_faces.objects_empty";
  };
  readonly assistant_activity: {
    readonly chip: "assistant_activity.chip";
    readonly title: "assistant_activity.title";
    readonly empty: "assistant_activity.empty";
    readonly unknown_tool: "assistant_activity.unknown_tool";
    readonly photo_one: "assistant_activity.photo_one";
    readonly photo_other: "assistant_activity.photo_other";
    readonly show_photos: "assistant_activity.show_photos";
    readonly tools: {
      readonly add_tags: "assistant_activity.tools.add_tags";
      readonly album_add_photos: "assistant_activity.tools.album_add_photos";
      readonly album_remove_photos: "assistant_activity.tools.album_remove_photos";
      readonly apply_weights: "assistant_activity.tools.apply_weights";
      readonly assign_faces: "assistant_activity.tools.assign_faces";
      readonly auto_cull: "assistant_activity.tools.auto_cull";
      readonly batch_set_favorite: "assistant_activity.tools.batch_set_favorite";
      readonly batch_set_rating: "assistant_activity.tools.batch_set_rating";
      readonly batch_set_rejected: "assistant_activity.tools.batch_set_rejected";
      readonly clear_category_override: "assistant_activity.tools.clear_category_override";
      readonly clear_sequence_override: "assistant_activity.tools.clear_sequence_override";
      readonly confirm_culling_groups: "assistant_activity.tools.confirm_culling_groups";
      readonly create_album: "assistant_activity.tools.create_album";
      readonly cull_apply: "assistant_activity.tools.cull_apply";
      readonly delete_photos: "assistant_activity.tools.delete_photos";
      readonly export_metadata: "assistant_activity.tools.export_metadata";
      readonly junk_clear: "assistant_activity.tools.junk_clear";
      readonly junk_reject: "assistant_activity.tools.junk_reject";
      readonly override_categories: "assistant_activity.tools.override_categories";
      readonly override_category: "assistant_activity.tools.override_category";
      readonly override_sequence: "assistant_activity.tools.override_sequence";
      readonly recompute_scores: "assistant_activity.tools.recompute_scores";
      readonly remove_tags: "assistant_activity.tools.remove_tags";
      readonly restore_weight_snapshot: "assistant_activity.tools.restore_weight_snapshot";
      readonly set_caption: "assistant_activity.tools.set_caption";
      readonly set_annotations: "assistant_activity.tools.set_annotations";
      readonly clear_annotations: "assistant_activity.tools.clear_annotations";
      readonly set_favorite: "assistant_activity.tools.set_favorite";
      readonly set_rating: "assistant_activity.tools.set_rating";
      readonly set_rejected: "assistant_activity.tools.set_rejected";
      readonly start_scan: "assistant_activity.tools.start_scan";
      readonly create_photo_stack: "assistant_activity.tools.create_photo_stack";
      readonly update_photo_stack: "assistant_activity.tools.update_photo_stack";
      readonly unstack_photos: "assistant_activity.tools.unstack_photos";
      readonly import_ai_edit: "assistant_activity.tools.import_ai_edit";
      readonly link_made_from: "assistant_activity.tools.link_made_from";
      readonly update_person: "assistant_activity.tools.update_person";
      readonly create_person: "assistant_activity.tools.create_person";
      readonly unassign_faces: "assistant_activity.tools.unassign_faces";
      readonly merge_persons: "assistant_activity.tools.merge_persons";
      readonly delete_person: "assistant_activity.tools.delete_person";
      readonly set_location: "assistant_activity.tools.set_location";
      readonly set_capture_dates: "assistant_activity.tools.set_capture_dates";
      readonly reset_from_file: "assistant_activity.tools.reset_from_file";
      readonly update_album: "assistant_activity.tools.update_album";
      readonly delete_album: "assistant_activity.tools.delete_album";
      readonly undo_change: "assistant_activity.tools.undo_change";
    };
    readonly ui: {
      readonly ui_navigate: "assistant_activity.ui.ui_navigate";
      readonly ui_set_gallery_filters: "assistant_activity.ui.ui_set_gallery_filters";
      readonly ui_open_photo: "assistant_activity.ui.ui_open_photo";
      readonly ui_open_album: "assistant_activity.ui.ui_open_album";
      readonly ui_show_photos: "assistant_activity.ui.ui_show_photos";
      readonly ui_select_photos: "assistant_activity.ui.ui_select_photos";
      readonly ui_clear_selection: "assistant_activity.ui.ui_clear_selection";
      readonly ui_next_page: "assistant_activity.ui.ui_next_page";
      readonly ui_show_culling_group: "assistant_activity.ui.ui_show_culling_group";
      readonly ui_show_culling_plan: "assistant_activity.ui.ui_show_culling_plan";
      readonly ui_suggest_culling: "assistant_activity.ui.ui_suggest_culling";
      readonly ui_show_comparison: "assistant_activity.ui.ui_show_comparison";
    };
  };
  readonly assistant_access: {
    readonly label: "assistant_access.label";
    readonly on: "assistant_access.on";
    readonly off: "assistant_access.off";
    readonly locked: "assistant_access.locked";
    readonly allow: "assistant_access.allow";
    readonly stop: "assistant_access.stop";
    readonly turned_on: "assistant_access.turned_on";
    readonly turned_off: "assistant_access.turned_off";
    readonly failed: "assistant_access.failed";
    readonly account_on: "assistant_access.account_on";
    readonly account_off: "assistant_access.account_off";
  };
  readonly review: {
    readonly all: "review.all";
    readonly kept: "review.kept";
    readonly rejected: "review.rejected";
    readonly keep: "review.keep";
    readonly reset: "review.reset";
    readonly updated: "review.updated";
    readonly shortcut: "review.shortcut";
  };
  readonly capture_date: {
    readonly title: "capture_date.title";
    readonly invalid: "capture_date.invalid";
    readonly counts: "capture_date.counts";
    readonly samples: "capture_date.samples";
    readonly photo: "capture_date.photo";
    readonly before: "capture_date.before";
    readonly after: "capture_date.after";
    readonly error: "capture_date.error";
    readonly reset_hint: "capture_date.reset_hint";
    readonly use_file: "capture_date.use_file";
    readonly preview: "capture_date.preview";
    readonly apply: "capture_date.apply";
    readonly hint: "capture_date.hint";
    readonly mode_shift: "capture_date.mode_shift";
    readonly mode_exact: "capture_date.mode_exact";
    readonly mode: "capture_date.mode";
    readonly direction: "capture_date.direction";
    readonly earlier: "capture_date.earlier";
    readonly later: "capture_date.later";
    readonly days: "capture_date.days";
    readonly hours: "capture_date.hours";
    readonly minutes: "capture_date.minutes";
    readonly seconds: "capture_date.seconds";
    readonly unit_d: "capture_date.unit_d";
    readonly unit_h: "capture_date.unit_h";
    readonly unit_min: "capture_date.unit_min";
    readonly unit_s: "capture_date.unit_s";
    readonly quick: "capture_date.quick";
    readonly summary_earlier: "capture_date.summary_earlier";
    readonly summary_later: "capture_date.summary_later";
    readonly exact_label: "capture_date.exact_label";
    readonly reference: "capture_date.reference";
    readonly exact_label_set: "capture_date.exact_label_set";
    readonly invalid_set: "capture_date.invalid_set";
    readonly summary_set: "capture_date.summary_set";
    readonly corrected_time: "capture_date.corrected_time";
    readonly camera_time: "capture_date.camera_time";
    readonly camera_time_unknown: "capture_date.camera_time_unknown";
    readonly offset_tooltip: "capture_date.offset_tooltip";
    readonly already_corrected: "capture_date.already_corrected";
    readonly already_corrected_one: "capture_date.already_corrected_one";
  };
  readonly organization_history: {
    readonly title: "organization_history.title";
    readonly hint: "organization_history.hint";
    readonly gps: "organization_history.gps";
    readonly date: "organization_history.date";
    readonly review: "organization_history.review";
    readonly logical_review: "organization_history.logical_review";
    readonly revert: "organization_history.revert";
    readonly reverted: "organization_history.reverted";
    readonly empty: "organization_history.empty";
    readonly part: "organization_history.part";
    readonly success: "organization_history.success";
    readonly conflict: "organization_history.conflict";
    readonly unavailable: "organization_history.unavailable";
    readonly error: "organization_history.error";
    readonly manual_gps: "organization_history.manual_gps";
    readonly capture_date: "organization_history.capture_date";
    readonly manual_date: "organization_history.manual_date";
    readonly stars: "organization_history.stars";
    readonly favorite: "organization_history.favorite";
    readonly rejected: "organization_history.rejected";
    readonly kept: "organization_history.kept";
    readonly yes: "organization_history.yes";
    readonly no: "organization_history.no";
    readonly unknown: "organization_history.unknown";
    readonly photo_count: "organization_history.photo_count";
    readonly field: "organization_history.field";
    readonly entry_action: "organization_history.entry_action";
    readonly stack: "organization_history.stack";
    readonly limits_title: "organization_history.limits_title";
    readonly limits: "organization_history.limits";
    readonly reload: "organization_history.reload";
    readonly preview_action: "organization_history.preview_action";
    readonly restore_preview: "organization_history.restore_preview";
    readonly superseded: "organization_history.superseded";
    readonly unavailable_photos: "organization_history.unavailable_photos";
    readonly stays_reviewed: "organization_history.stays_reviewed";
    readonly too_large: "organization_history.too_large";
    readonly too_old: "organization_history.too_old";
    readonly restore_preview_plural: "organization_history.restore_preview_plural";
    readonly photo_changes: "organization_history.photo_changes";
    readonly open_photo: "organization_history.open_photo";
    readonly various: "organization_history.various";
    readonly unchanged: "organization_history.unchanged";
    readonly decision: "organization_history.decision";
  };
  readonly stacks: {
    readonly review_help: "stacks.review_help";
    readonly loaded: "stacks.loaded";
    readonly more_may_follow: "stacks.more_may_follow";
    readonly continue_editing: "stacks.continue_editing";
    readonly manual_empty: "stacks.manual_empty";
    readonly reject_focused: "stacks.reject_focused";
    readonly reject_excluded: "stacks.reject_excluded";
    readonly reject_count: "stacks.reject_count";
    readonly reject_help: "stacks.reject_help";
    readonly manual_help: "stacks.manual_help";
    readonly back_gallery: "stacks.back_gallery";
    readonly stack_cover: "stacks.stack_cover";
    readonly invalid_scope: "stacks.invalid_scope";
    readonly suggestions: "stacks.suggestions";
    readonly suggestions_empty: "stacks.suggestions_empty";
    readonly suggestion_duplicate: "stacks.suggestion_duplicate";
    readonly suggestion_edit_members: "stacks.suggestion_edit_members";
    readonly suggestion_skip: "stacks.suggestion_skip";
    readonly suggestion_skip_group: "stacks.suggestion_skip_group";
    readonly suggestions_error: "stacks.suggestions_error";
    readonly suggestions_reload: "stacks.suggestions_reload";
    readonly previous: "stacks.previous";
    readonly next: "stacks.next";
    readonly browse_position: "stacks.browse_position";
    readonly manage: "stacks.manage";
    readonly manage_short: "stacks.manage_short";
    readonly title: "stacks.title";
    readonly create: "stacks.create";
    readonly hint: "stacks.hint";
    readonly member_count: "stacks.member_count";
    readonly member_count_plural: "stacks.member_count_plural";
    readonly open_member: "stacks.open_member";
    readonly open_member_at_position: "stacks.open_member_at_position";
    readonly cover_for: "stacks.cover_for";
    readonly cover: "stacks.cover";
    readonly move_up: "stacks.move_up";
    readonly move_down: "stacks.move_down";
    readonly remove: "stacks.remove";
    readonly add_selected: "stacks.add_selected";
    readonly add_selected_plural: "stacks.add_selected_plural";
    readonly select_all: "stacks.select_all";
    readonly unstack: "stacks.unstack";
    readonly read_only: "stacks.read_only";
    readonly dissolve_hint: "stacks.dissolve_hint";
    readonly error: "stacks.error";
    readonly conflict: "stacks.conflict";
    readonly unavailable: "stacks.unavailable";
    readonly reload: "stacks.reload";
    readonly saved: "stacks.saved";
    readonly expand_all: "stacks.expand_all";
    readonly collapse: "stacks.collapse";
    readonly folded_scope: "stacks.folded_scope";
    readonly explicit_only: "stacks.explicit_only";
    readonly badge: "stacks.badge";
    readonly badge_filtered: "stacks.badge_filtered";
    readonly stack_id: "stacks.stack_id";
    readonly position: "stacks.position";
    readonly stacked: "stacks.stacked";
    readonly suggestion_skipped: "stacks.suggestion_skipped";
    readonly stack_failed: "stacks.stack_failed";
    readonly suggestion_failed: "stacks.suggestion_failed";
    readonly regroup_policy: "stacks.regroup_policy";
    readonly regroup_combine: "stacks.regroup_combine";
    readonly regroup_selected: "stacks.regroup_selected";
    readonly regroup_combine_hint: "stacks.regroup_combine_hint";
    readonly regroup_selected_hint: "stacks.regroup_selected_hint";
    readonly regroup_counts: "stacks.regroup_counts";
    readonly regroup_extra: "stacks.regroup_extra";
    readonly regroup_extra_plural: "stacks.regroup_extra_plural";
    readonly regroup_focus: "stacks.regroup_focus";
    readonly regroup_focus_cover: "stacks.regroup_focus_cover";
    readonly regroup_sources: "stacks.regroup_sources";
    readonly regroup_moved: "stacks.regroup_moved";
    readonly regroup_retained: "stacks.regroup_retained";
    readonly regroup_singleton: "stacks.regroup_singleton";
    readonly regroup_absorbed: "stacks.regroup_absorbed";
    readonly regroup_retry: "stacks.regroup_retry";
    readonly regroup_limit: "stacks.regroup_limit";
    readonly regroup_minimum: "stacks.regroup_minimum";
    readonly regroup_summary: "stacks.regroup_summary";
  };
  readonly immich_diagnostics: {
    readonly title: "immich_diagnostics.title";
    readonly read_only: "immich_diagnostics.read_only";
    readonly configuration: "immich_diagnostics.configuration";
    readonly configured: "immich_diagnostics.configured";
    readonly not_configured: "immich_diagnostics.not_configured";
    readonly mapping_rules: "immich_diagnostics.mapping_rules";
    readonly mapping_sample: "immich_diagnostics.mapping_sample";
    readonly sample_hint: "immich_diagnostics.sample_hint";
    readonly last_push: "immich_diagnostics.last_push";
    readonly unknown: "immich_diagnostics.unknown";
    readonly version: "immich_diagnostics.version";
    readonly stack_version_ok: "immich_diagnostics.stack_version_ok";
    readonly stack_version_old: "immich_diagnostics.stack_version_old";
    readonly not_checked: "immich_diagnostics.not_checked";
    readonly connected: "immich_diagnostics.connected";
    readonly access_denied: "immich_diagnostics.access_denied";
    readonly unreachable: "immich_diagnostics.unreachable";
    readonly invalid_response: "immich_diagnostics.invalid_response";
    readonly invalid_config: "immich_diagnostics.invalid_config";
    readonly failed: "immich_diagnostics.failed";
    readonly refresh: "immich_diagnostics.refresh";
    readonly test: "immich_diagnostics.test";
  };
  readonly metadata_sources: {
    readonly title: "metadata_sources.title";
    readonly personal: "metadata_sources.personal";
    readonly catalog: "metadata_sources.catalog";
    readonly local: "metadata_sources.local";
    readonly xmp: "metadata_sources.xmp";
    readonly unrecorded: "metadata_sources.unrecorded";
    readonly typed: "metadata_sources.typed";
    readonly shared_tags: "metadata_sources.shared_tags";
    readonly no_tags: "metadata_sources.no_tags";
    readonly date_override: "metadata_sources.date_override";
    readonly gps_override: "metadata_sources.gps_override";
    readonly tag_limit: "metadata_sources.tag_limit";
    readonly failed: "metadata_sources.failed";
    readonly help_title: "metadata_sources.help_title";
    readonly help: "metadata_sources.help";
    readonly field: "metadata_sources.field";
    readonly value: "metadata_sources.value";
    readonly source: "metadata_sources.source";
    readonly all_fields: "metadata_sources.all_fields";
    readonly all_tags: "metadata_sources.all_tags";
  };
  readonly related_files: {
    readonly title: "related_files.title";
    readonly photo: "related_files.photo";
    readonly raw: "related_files.raw";
    readonly jpeg: "related_files.jpeg";
    readonly xmp_full: "related_files.xmp_full";
    readonly xmp_basename: "related_files.xmp_basename";
    readonly xmp_fallback: "related_files.xmp_fallback";
    readonly acr: "related_files.acr";
    readonly dtdata: "related_files.dtdata";
    readonly available: "related_files.available";
    readonly missing: "related_files.missing";
    readonly unavailable: "related_files.unavailable";
    readonly link: "related_files.link";
    readonly indexed: "related_files.indexed";
    readonly raw_download: "related_files.raw_download";
    readonly unchecked: "related_files.unchecked";
    readonly multiple_raw: "related_files.multiple_raw";
    readonly basename_unverified: "related_files.basename_unverified";
    readonly failed: "related_files.failed";
    readonly help_title: "related_files.help_title";
    readonly help: "related_files.help";
    readonly multi_user_scope: "related_files.multi_user_scope";
  };
  readonly keyword_catalog: {
    readonly title: "keyword_catalog.title";
    readonly search: "keyword_catalog.search";
    readonly find: "keyword_catalog.find";
    readonly error: "keyword_catalog.error";
    readonly count: "keyword_catalog.count";
    readonly manage_named: "keyword_catalog.manage_named";
    readonly manage: "keyword_catalog.manage";
    readonly reload: "keyword_catalog.reload";
    readonly next: "keyword_catalog.next";
    readonly previous: "keyword_catalog.previous";
    readonly target: "keyword_catalog.target";
    readonly preview: "keyword_catalog.preview";
    readonly targets: "keyword_catalog.targets";
    readonly rename_preview: "keyword_catalog.rename_preview";
    readonly remove_preview: "keyword_catalog.remove_preview";
    readonly uncertain: "keyword_catalog.uncertain";
    readonly changed: "keyword_catalog.changed";
    readonly help: "keyword_catalog.help";
    readonly boundary: "keyword_catalog.boundary";
    readonly literal: "keyword_catalog.literal";
  };
  readonly keyword_hierarchy: {
    readonly title: "keyword_hierarchy.title";
    readonly error: "keyword_hierarchy.error";
    readonly expand: "keyword_hierarchy.expand";
    readonly filter: "keyword_hierarchy.filter";
    readonly empty: "keyword_hierarchy.empty";
    readonly more: "keyword_hierarchy.more";
    readonly unavailable: "keyword_hierarchy.unavailable";
    readonly help: "keyword_hierarchy.help";
    readonly edit: {
      readonly add_path: "keyword_hierarchy.edit.add_path";
      readonly operation: "keyword_hierarchy.edit.operation";
      readonly name: "keyword_hierarchy.edit.name";
      readonly parent: "keyword_hierarchy.edit.parent";
      readonly root: "keyword_hierarchy.edit.root";
      readonly levels: "keyword_hierarchy.edit.levels";
      readonly selection: "keyword_hierarchy.edit.selection";
      readonly applying: "keyword_hierarchy.edit.applying";
      readonly before: "keyword_hierarchy.edit.before";
      readonly after: "keyword_hierarchy.edit.after";
      readonly summary: "keyword_hierarchy.edit.summary";
      readonly spelling: "keyword_hierarchy.edit.spelling";
      readonly boundary: "keyword_hierarchy.edit.boundary";
      readonly preview: "keyword_hierarchy.edit.preview";
      readonly uncertain: "keyword_hierarchy.edit.uncertain";
      readonly help: "keyword_hierarchy.edit.help";
      readonly assign: "keyword_hierarchy.edit.assign";
      readonly remove: "keyword_hierarchy.edit.remove";
      readonly rename: "keyword_hierarchy.edit.rename";
      readonly move: "keyword_hierarchy.edit.move";
      readonly delete_branch: "keyword_hierarchy.edit.delete_branch";
      readonly error: "keyword_hierarchy.edit.error";
      readonly scope_changed: "keyword_hierarchy.edit.scope_changed";
      readonly changed: "keyword_hierarchy.edit.changed";
      readonly help_label: "keyword_hierarchy.edit.help_label";
    };
    readonly help_label: "keyword_hierarchy.help_label";
  };
  readonly macos_app: {
    readonly onboarding: {
      readonly welcome_title: "macos_app.onboarding.welcome_title";
      readonly welcome_body: "macos_app.onboarding.welcome_body";
      readonly welcome_private: "macos_app.onboarding.welcome_private";
      readonly continue: "macos_app.onboarding.continue";
      readonly back: "macos_app.onboarding.back";
      readonly skip: "macos_app.onboarding.skip";
      readonly open_facet: "macos_app.onboarding.open_facet";
      readonly step_of: "macos_app.onboarding.step_of";
    };
    readonly this_mac: {
      readonly title: "macos_app.this_mac.title";
      readonly body: "macos_app.this_mac.body";
      readonly chip: "macos_app.this_mac.chip";
      readonly memory: "macos_app.this_mac.memory";
      readonly disk: "macos_app.this_mac.disk";
      readonly free_gb: "macos_app.this_mac.free_gb";
      readonly gpu: "macos_app.this_mac.gpu";
      readonly gpu_after_setup: "macos_app.this_mac.gpu_after_setup";
      readonly gpu_ok: "macos_app.this_mac.gpu_ok";
      readonly gpu_cpu: "macos_app.this_mac.gpu_cpu";
      readonly models_note: "macos_app.this_mac.models_note";
      readonly low_disk: "macos_app.this_mac.low_disk";
    };
    readonly folders: {
      readonly title: "macos_app.folders.title";
      readonly body: "macos_app.folders.body";
      readonly none: "macos_app.folders.none";
      readonly add: "macos_app.folders.add";
      readonly photos_note: "macos_app.folders.photos_note";
    };
    readonly setup: {
      readonly title: "macos_app.setup.title";
      readonly body: "macos_app.setup.body";
      readonly downloaded: "macos_app.setup.downloaded";
      readonly phase_environment: "macos_app.setup.phase_environment";
      readonly phase_library: "macos_app.setup.phase_library";
      readonly phase_check: "macos_app.setup.phase_check";
      readonly done_gpu: "macos_app.setup.done_gpu";
      readonly done_cpu: "macos_app.setup.done_cpu";
      readonly failed: "macos_app.setup.failed";
      readonly failed_generic: "macos_app.setup.failed_generic";
      readonly error_no_space: "macos_app.setup.error_no_space";
      readonly error_busy: "macos_app.setup.error_busy";
      readonly error_download: "macos_app.setup.error_download";
      readonly error_library: "macos_app.setup.error_library";
      readonly error_check: "macos_app.setup.error_check";
      readonly retry: "macos_app.setup.retry";
    };
    readonly ready: {
      readonly title: "macos_app.ready.title";
      readonly body: "macos_app.ready.body";
      readonly scan_now: "macos_app.ready.scan_now";
      readonly menu_note: "macos_app.ready.menu_note";
      readonly no_folders: "macos_app.ready.no_folders";
    };
    readonly menu: {
      readonly open: "macos_app.menu.open";
      readonly add_folder: "macos_app.menu.add_folder";
      readonly scan_all: "macos_app.menu.scan_all";
      readonly scanning: "macos_app.menu.scanning";
      readonly setup_window: "macos_app.menu.setup_window";
      readonly show_logs: "macos_app.menu.show_logs";
      readonly copy_diagnostics: "macos_app.menu.copy_diagnostics";
      readonly restart: "macos_app.menu.restart";
      readonly quit: "macos_app.menu.quit";
      readonly check_updates: "macos_app.menu.check_updates";
      readonly install_update: "macos_app.menu.install_update";
      readonly updating: "macos_app.menu.updating";
    };
    readonly status: {
      readonly stopped: "macos_app.status.stopped";
      readonly starting: "macos_app.status.starting";
      readonly running: "macos_app.status.running";
      readonly scanning: "macos_app.status.scanning";
      readonly scanning_count: "macos_app.status.scanning_count";
      readonly setting_up: "macos_app.status.setting_up";
      readonly setting_up_percent: "macos_app.status.setting_up_percent";
      readonly setup_failed: "macos_app.status.setup_failed";
      readonly error: "macos_app.status.error";
    };
    readonly server: {
      readonly no_port: "macos_app.server.no_port";
      readonly no_answer: "macos_app.server.no_answer";
      readonly crashed: "macos_app.server.crashed";
      readonly not_running: "macos_app.server.not_running";
      readonly open_from_menu: "macos_app.server.open_from_menu";
    };
    readonly scan: {
      readonly no_folders: "macos_app.scan.no_folders";
    };
    readonly install: {
      readonly dmg_title: "macos_app.install.dmg_title";
      readonly dmg_body: "macos_app.install.dmg_body";
      readonly copy: "macos_app.install.copy";
      readonly quit: "macos_app.install.quit";
      readonly move_title: "macos_app.install.move_title";
      readonly move_body: "macos_app.install.move_body";
    };
    readonly update: {
      readonly available_title: "macos_app.update.available_title";
      readonly available_body: "macos_app.update.available_body";
      readonly install: "macos_app.update.install";
      readonly later: "macos_app.update.later";
      readonly open_page: "macos_app.update.open_page";
      readonly not_writable: "macos_app.update.not_writable";
      readonly up_to_date_title: "macos_app.update.up_to_date_title";
      readonly up_to_date_body: "macos_app.update.up_to_date_body";
      readonly check_failed: "macos_app.update.check_failed";
      readonly install_failed: "macos_app.update.install_failed";
      readonly no_download: "macos_app.update.no_download";
      readonly bad_checksum: "macos_app.update.bad_checksum";
      readonly bad_app: "macos_app.update.bad_app";
      readonly scan_running: "macos_app.update.scan_running";
      readonly scan_status_unavailable: "macos_app.update.scan_status_unavailable";
      readonly viewer_busy: "macos_app.update.viewer_busy";
    };
  };
  readonly library_upgrade: {
    readonly intro: "library_upgrade.intro";
    readonly running: "library_upgrade.running";
    readonly waiting: "library_upgrade.waiting";
    readonly no_space: "library_upgrade.no_space";
    readonly lock_folder: "library_upgrade.lock_folder";
    readonly failed: "library_upgrade.failed";
  };
  readonly photo_annotations: {
    readonly title: "photo_annotations.title";
    readonly show: "photo_annotations.show";
    readonly hide: "photo_annotations.hide";
    readonly retry: "photo_annotations.retry";
    readonly other_shape: "photo_annotations.other_shape";
    readonly shown_count: "photo_annotations.shown_count";
    readonly show_scores: "photo_annotations.show_scores";
    readonly show_members: "photo_annotations.show_members";
    readonly score: "photo_annotations.score";
    readonly reset: "photo_annotations.reset";
  };
  readonly addons: {
    readonly title: "addons.title";
    readonly help: "addons.help";
    readonly guide: "addons.guide";
    readonly off: "addons.off";
    readonly refused_unlock: "addons.refused_unlock";
    readonly refused_local: "addons.refused_local";
    readonly load_failed: "addons.load_failed";
    readonly empty: "addons.empty";
    readonly version: "addons.version";
    readonly may: "addons.may";
    readonly permission: {
      readonly photos_read: "addons.permission.photos_read";
      readonly gps_write: "addons.permission.gps_write";
      readonly dates_write: "addons.permission.dates_write";
      readonly ratings_write: "addons.permission.ratings_write";
      readonly tags_write: "addons.permission.tags_write";
      readonly annotations_write: "addons.permission.annotations_write";
      readonly made_from_write: "addons.permission.made_from_write";
      readonly captions_write: "addons.permission.captions_write";
      readonly albums_write: "addons.permission.albums_write";
      readonly sets_write: "addons.permission.sets_write";
    };
    readonly open: "addons.open";
    readonly open_in: "addons.open_in";
    readonly tokens: "addons.tokens";
    readonly no_token: "addons.no_token";
    readonly locked: "addons.locked";
    readonly needs_editor: "addons.needs_editor";
    readonly token_for: "addons.token_for";
    readonly token_once: "addons.token_once";
    readonly capped: "addons.capped";
    readonly outdated: "addons.outdated";
    readonly revoke_title: "addons.revoke_title";
    readonly revoke_message: "addons.revoke_message";
    readonly gone: "addons.gone";
    readonly gone_hint: "addons.gone_hint";
    readonly gone_locked: "addons.gone_locked";
    readonly refused_folders: "addons.refused_folders";
    readonly badge: "addons.badge";
  };
}

const TREE = `
logical_assets{refresh_error
title
preserve
choose_files
member_limit
primary
primary_missing
primary_for
review_group
review_primary
ungroup
preview_ungroup
confirm_group
confirm_primary
confirm_ungroup
rating
favorite
acknowledge
updated
no_candidates
load_error
review_error
apply_error}
photo_refresh{limit
title
description
one
many
start
completed
failed
reasons{unavailable
changed
busy
failed}}
ui{title
switch_language
theme
dark_mode
light_mode
version
display_menu
jobs_diagnostics
copy_failed
filters{type
person
tag
search
all
all_people
all_cameras
all_lenses
all_patterns
filename_placeholder}
toggles{hide_blinks
best_of_burst
hide_duplicates
hide_details}
buttons{filters
compare
manage
apply
reset_all
clear
clear_all
copy
share
view
rename
delete
remove
dismiss
merge
back
cancel
download
save
saving
load_more}
sort{date}
labels{photos
photo_count
photo
selected
of
from
to
loading
na}
badges{best
best_of_burst
best_of_bracket
best_of_panorama
best_of_hdr_panorama
best_of_duplicate
blink
bw
dup
rejected}}
dialog{cancel
confirm
close
ok
connect_assistant{title
menu
intro
no_tokens
col_created
col_last_used
never_used
revoke
revoke_confirm
revoke_confirm_yes
revoked
load_failed
name_label
name_placeholder
level_label
level_readonly
level_user
level_edition
level_edition_badge
mint
mint_failed
revoke_failed
mint_limit
open_install_remote
open_install_locked
unlock_for_full_editing
copied
revoke_aria
revoke_confirm_yes_aria
cancel_revoke_aria
token_created_announce
manage_tokens
tab_connected
tab_not_connected
prompt_heading
prompt_warning
prompt_box_aria
copy_prompt
done
prompt_intro
prompt_label_server
prompt_label_url
prompt_label_transport
prompt_label_header
prompt_label_access
prompt_token_rules
prompt_verify
prompt_capabilities
inpage_toggle
inpage_hint
inpage_insecure
inpage_changed
inpage_changed_plural}}
pagination{scroll_for_more
end_of_results}
tooltip{not_computed
category
aesthetic
quality_score
face_quality
face_sharpness
eye_sharpness
tech_sharpness
composition
pattern
power_points
leading_lines
exposure
color
contrast
dynamic_range
saturation
luminance
noise
bonus_section
isolation
camera
lens
focal
aperture
shutter
iso
faces
face_ratio
face_confidence
face_sharp
blink
rule_of_thirds
lines
top_picks
monochrome
silhouette_label
topiq_score
histogram_spread
star_rating
aesthetic_iaa
face_quality_iqa
liqe_score
qrealign_score
aesthetic_v25
deqa_score
subject_sharpness
subject_prominence
subject_placement
bg_separation
form_section
form_symmetry
form_balance
form_edge_entropy
form_fractal
color_harmony
caption
filter_by_person
histogram
focal_35mm
exposure_compensation
flash
flash_fired
flash_off
white_balance
white_balance_auto
white_balance_manual
metering
metering_unknown
metering_average
metering_center_weighted
metering_spot
metering_multi_spot
metering_pattern
metering_partial
metering_other
dimensions
file_size
folder
copy_folder
artist
copyright
raw_companion}
photoCard{embed_to_file
duplicate_set
burst_set
sequence_set
stack_set
open_detail
key_hint}
notifications{copied
copied_count
copied_count_plural
link_copied
copy_failed
folder_copied
folder_copy_failed
person_renamed
failed_rename
error_merging
error_deleting
faces_assigned
metadata_embedded
metadata_unchanged
metadata_sidecar_only
metadata_embed_failed
connection_error
downloading_count
downloading_count_plural
downloaded_count
downloaded_count_plural}
manage_persons{title
instructions
no_selection
select_second
ready_to_merge
source_label
target_label
confirm_merge
confirm_delete
select_target
merge_explanation
change_avatar
select_avatar
enter_new_name
assign_face
select_face
select_person
search_persons
error_loading_persons
suggest_merges
person_fallback
photos_count
unassigned
face_number
loading
no_faces_in_photo
error_loading_faces
error_self_merge
error_avatar
error_assigning_faces
rename_person
confirm_remove_person
remove_person_title
new_person
needs_naming
needs_naming_help
named
needs_naming_empty
sort{count_desc
count_asc
quality_asc
quality_desc}
new_person_dialog{title
name_placeholder
save}}
compare{help
title
header
comparisons
category
strategy
photo_a
photo_b
loading
no_photos
change_category
score_prefix
failed_to_load
strategies{learning
uncertainty
boundary
active
random}
strategy_help{title
learning_title
learning_desc
uncertainty_title
uncertainty_desc
boundary_title
boundary_desc
active_title
active_desc
random_title
random_desc}
keyboard{hint
left_wins
right_wins
equal
skip}
actions{equal_quality
cant_compare
suggest_weights
apply_config
recalculate
reset_weights
reset_all
recalculating
saving
loading}
tooltips{equal_quality
cant_compare
suggest_weights
suggest_weights_disabled
apply_config
recalculate
reset_weights
reset_all
strategy_info
how_it_works}
stats{title
total
a_label
b_label
ties
total_comparisons
a_wins
b_wins
ties_label}
weights{title
score_preview
category_label
property
col_a
col_b
col_weight
col_pct
no_significant_changes
weight_changes
learned_from
incl_ties
prediction_accuracy
mispredicted
already_good
groups{quality
composition
technical
bonus}
labels{aesthetic
quality_score
face_quality
face_sharpness
eye_sharpness
tech_sharpness
composition
power_points
leading_lines
exposure
color
contrast
dynamic_range
saturation
noise_inv
isolation}
help{title
step1_title
step1_desc
step2_title
step2_desc
step3_title
step3_positive
step3_zero
step3_negative
step4_title
step4_desc
tip}}
modal{title
photo
current
select_category
analyze
apply_override
no_conflicts
filter_conflicts
suggested_changes
photo_values
cancel}
confirm{reset_title
reset_body
recalculate_title
recalculate_body
apply_title
apply_body
confirm_button
cancel_button}
notify{data_reset
recalculate_complete
weights_saved
category_changed}
error{load_pair
reset_failed
recalculate_failed
select_category_first
no_weight_changes
save_weights_failed
no_suggestions
suggestions_failed
category_change_failed
override_failed
analyze_failed}}
person_page{title}
sort_groups{general
face_metrics
technical
color
exposure
composition
subject_saliency
content
camera}
sort_options{aggregate
aesthetic
qrealign_score
date_taken
date_added
date_added_library
star_rating
face_quality
eye_sharpness
face_sharpness
face_ratio
face_count
tech_sharpness
contrast_score
noise_sigma
color_score
mean_saturation
exposure_score
mean_luminance
histogram_spread
dynamic_range_stops
comp_score
power_point_score
leading_lines_score
isolation_bonus
f_stop
focal_length
shutter_speed
topiq_score
quality_score
deqa_score
aesthetic_iaa
aesthetic_v25
liqe_score
face_quality_iqa
composition_pattern
subject_sharpness
subject_prominence
subject_placement
bg_separation
face_confidence
is_favorite
is_rejected
narrative_moment_confidence}
photo_types{all
top_picks
portraits
people
landscapes
architecture
nature
animals
art
bw
low_light
silhouettes
macro
astro
street
long_exposure
aerial
concert}
filter_labels{quality
type
camera
lens
search
tag
person
min_score
max_score
composition_pattern}
errors{person_not_found
photo_not_found
thumbnail_not_found
database_error
rate_limited
access_denied
edition_expired
server_error
action_load_failed
action_failed
library_busy
server_detail}
language{en
fr
de
it
es}
rating{stars
favorite
rejected
min_rating
favorites_only
hide_rejected
set_rating
add_favorite
remove_favorite
mark_rejected
unmark_rejected
rejected_badge
rating_badge
stars_out_of_five}
similar{title
find_similar
loading
no_results
similarity
min_similarity
visual
persons
date
score
mode_visual
mode_color
mode_person
no_faces
no_histogram
no_visual_features}
merge_suggestions{title
subtitle
no_suggestions
group_label
similarity
avg
persons_count
threshold
all_reviewed
merged_success
loading
load_error
error_self_merge
person_fallback}
stats{reset_series
series_selected_count
more_series_scroll
series_limit
no_series_selected
chart_series
show_chart_data
help
title
total_photos
total_persons
avg_score
total_faces
date_range
gear
cameras
model
count
lenses
category_distribution
avg
score_distribution
score_histogram
export_csv
timeline
photos_over_time
period
top_cameras
cameras_by_score
lenses_by_score
combos_by_score
categories_score_profile
categories_aperture
categories_focal_length
category_metric_title
categories_gear_profile
avg_aesthetic
metric_correlations
correlation_description
load_correlations
loading
no_data
heatmap_tooltip
back
focal_35mm
photos_per_year
gear_metric_label
profile_series
profile_series_count
tabs{gear
settings
timeline
correlations}
charts{camera_bodies
lenses
camera_lens_combos
iso_distribution
aperture_usage
focal_length
shutter_speed
photos_per_month
photos_per_year
day_of_week
hour_of_day
hours_heatmap
top_days
lens_sweet_spot
quality_progression
camera_noise
composition_effectiveness
category_distribution
score_distribution}
correlations{x_axis
y_metrics
group_by
chart_type
min_samples
none
select_metric
error
buckets
dimensions{iso
f_stop
focal_length
camera_model
lens_model
date_month
date_year
composition_pattern
category
aggregate
aesthetic
tech_sharpness
comp_score
face_quality
color_score
exposure_score
noise_sigma
contrast_score
mean_saturation
face_ratio
star_rating}
metrics{aggregate
aesthetic
tech_sharpness
noise_sigma
comp_score
face_quality
color_score
exposure_score
contrast_score
dynamic_range_stops
mean_saturation
isolation_bonus
quality_score
power_point_score
leading_lines_score
eye_sharpness
face_sharpness
face_ratio
face_confidence
histogram_spread
mean_luminance
star_rating
topiq_score}
chart_types{line
area
bar
horizontalBar
radar
scatter}
presets{label
scores_by_year
noise_vs_iso
score_by_category
score_by_focal_length}}
axes{count
photos
score
avg_score
iso
aperture
focal_length
shutter_speed
month
year
hour
day_of_week
camera
aggregate
aesthetic
sharpness
noise
composition
color
pattern
noise_level
exposure
face_quality
contrast}
days{sun
mon
tue
wed
thu
fri
sat}
category_metrics{avg_f_stop
avg_focal_length
avg_iso
avg_score
avg_aesthetic
avg_sharpness
avg_contrast}
gear_profile_help{tooltip
description}
weight_impact{title
description
load
empty
configured
actual_impact
dims{aesthetic
composition
face_quality
face_sharpness
eye_sharpness
tech_sharpness
exposure
color
quality
contrast
dynamic_range
saturation
noise
isolation
power_point
leading_lines
aesthetic_iaa
face_quality_iqa
liqe
subject_sharpness
subject_prominence
subject_placement
bg_separation}}
filter{date_from
date_to
category
all_categories
apply
clear}
categories{tab
help_toggle
subtabs{breakdown
weights
correlations
overlap}
summary{total
categorized
uncategorized}
breakdown{title
photo_counts
select_category
avg_scores
score_distribution}
weights{title
radar_title
radar_help
heatmap_title
heatmap_help
select_categories
editor_title
editor_intro
select_to_edit
weights_section
weights_hint
total_weight
normalize
save
saving
saved
save_error
save_note
recompute
recomputing
recomputed
recompute_error
corr_title
corr_hint
corr_loading
preview_title
preview_hint
preview_loading
current_label
preview_label
current_avg
preview_avg
delta
photos_improved
photos_degraded
photos_unchanged
modifiers_title
modifiers_hint
bonus
noise_tolerance
skip_clipping
skip_oversaturation
clipping_multiplier
apply_blink_penalty}
correlations{title
heatmap_title
heatmap_help
detail_title
detail_help
select_category
configured
actual_r
positive
negative
neutral
mismatch}
overlap{title
loading
top_overlaps
pair
overlap_count
per_category
priority
assigned
matched
captured
uncategorized_photos}
help{breakdown
weights
correlations
overlap}
dim_hints{aesthetic
composition
face_quality
eye_sharpness
tech_sharpness
exposure
color
quality
contrast
dynamic_range
isolation
leading_lines}
mod_hints{bonus
noise_tolerance
clipping_multiplier
skip_clipping
skip_oversaturation
apply_blink_penalty}
dimensions{aesthetic
composition
face_quality
eye_sharpness
tech_sharpness
exposure
color
quality
contrast
dynamic_range
isolation
leading_lines}}
gear_metrics{count
avg_score
avg_aesthetic
avg_sharpness
avg_composition
avg_exposure
avg_color
avg_iso
avg_f_stop
avg_focal_length
avg_face_count
avg_monochrome
avg_dynamic_range
usage_timeline}}
login{title
password_label
placeholder
submit
invalid_password
username_label
username_placeholder
invalid_credentials}
edition{label
unlock_title
unlock_description
unlock_button
lock_title
lock_failed
password_placeholder
invalid_password
read_only_hint}
nav{gallery
gallery_tooltip
stats
persons
compare
albums
culling
scenes
memories
timeline
folders
map
capsules
junk_sweep
help
more
navigation
page_actions
tooltips{albums
capsules
timeline
folders
persons
map
culling
scenes
junk_sweep
stats
compare}}
auth{logout
username
password
login
invalid_credentials
error
config_unreadable
storage_blocked
user_menu}
gallery{face_outlines
reset_display
help
all_photos
collection_totals_compact
sort
sort_current
sort_aggregate
sort_aesthetic
sort_date
sort_composition
sort_face_quality
sort_my_taste
sort_relevance
my_taste_badge_tooltip
my_taste_badge_unmeasured
sort_desc
sort_asc
filters
search_placeholder
search_chip
semantic_search_chip
semantic_search
semantic_search_placeholder
clear_search
clear_semantic_search
photo_count_one
photo_count
no_photos
camera
lens
tag
person
person_add
all
aggregate_score
sort_score
score_range
aesthetic_range
topiq_range
face_count_range
face_quality_range
composition_range
hide_details
hide_blinks
hide_bursts
hide_duplicates
reset_filters
scroll_to_top
scan_action
photo_grid
unknown_person
composition_pattern
semantic_search_info
semantic_search_threshold
semantic_search_threshold_hint
select_on_map
gps_radius
favorites_only
monochrome_only
thumbnail_size
layout_mode
layout_grid
layout_mosaic
date_from
date_to
sharpness_range
exposure_range
color_range
contrast_range
eye_sharpness_range
face_sharpness_range
iso_range
aperture_range
focal_range
dynamic_range
noise_range
quality_score_range
face_ratio_range
face_confidence_range
power_point_range
leading_lines_range
isolation_range
saturation_range
luminance_range
histogram_range
star_rating_range
aesthetic_iaa_range
face_quality_iqa_range
liqe_range
qrealign_range
aesthetic_v25_range
deqa_range
subject_sharpness_range
subject_prominence_range
subject_placement_range
bg_separation_range
no_geolocation
gps_clear
choose_folder
folder_clear
all_folders
use_this_folder
loading_photos
quality_tier
color_temp
file_type
raw_companion
hue
moment_confidence_range
channel_clip_highlight_range
channel_clip_shadow_range
manual_faces_need_review
manual_faces_review_hint
faces_need_names
faces_need_names_hint
faces_need_names_readonly_hint
help_none
no_capture_date
layout_list
zero_stars
zero_stars_help_title
zero_stars_help
semantic_search_help
review_controls_hint
display_controls_hint
sort_direction
criteria{recent_collections
recent_help
recent_album
recent_filter_count
clear_history
quick_help
label
visibility
remove
ranked
ranked_help
exact
pinned
similarity
no_location
field_labels{blinks_only
duplicates_only
hide_brackets
hide_panoramas}
logic{title
filtered
all_groups
all_people
text
tag
literal_text
smart_album
manual_album
set_scope
visibility
hidden_values
similar_help
similar_paused
paused_people
paused_visibility
type_defaults
any_people}}
hidden_banner{message
some_hidden
show_all
restore
showing_all
reason_bursts
reason_blinks
reason_duplicates
reason_brackets
reason_panoramas
reason_rejected}
render_migration{message
command_hint}
set_scope{message
partial}
pinned{chip
chip_plural
clear}
collection{all_photos
label
remove_filter}
first_scan{hint
native
docker
unlock
guide}
load_error{message
retry
page_failed}
tooltip_mode{label
hover
click
panel
off
panel_empty
panel_deselect
details}
panel_activation{label
hover
click
both}
panel_side{filters
details
left
right
tip
resize_filters
resize_details}
sequence_override{label
all
any
suppressed
forced
badge
badge_suppressed
badge_bracket}
selection{cover_only
move_bar
move_bar_help
select
outside_loaded
exclusions
count
cleared_by_view
clear
copy_filenames
copy_filename
download
copied
favorite
reject
rate
batch_favorited
batch_rejected
batch_rated
batch_partial
select_all
invert
compare
actions
edit_metadata
clear_rating
explicit_required
mark_sequence
edit_tags
mark_panorama
mark_hdr_panorama
marked_panorama
mark_needs_two
mark_needs_paths
mark_too_many
view_scope_active
view_scope_except
view_scope_offer
view_scope_select_all
view_scope_confirm_title
view_scope_confirm_message
view_scope_copy_message
view_scope_album_message
view_scope_mismatch
view_scope_empty
paths_too_many
download_confirm_title
download_confirm_message
download_progress
download_progress_failed
download_done
download_done_one
download_partial
download_cancelled
mark_bracket
marked_bracket
compare_queue_limit
compare_queue_requirements
targets{title
explicit
view
loaded
manual
stack_count}}
keep_top{label
help
preview
apply
selected
truncated}
sidebar{count_scope
count_scope_options
count_scope_types
count_scope_badges
display
categories
equipment
content
quality
date
face
composition
technical
extended_quality
saliency
exposure_range
ratings
add_filter
semantic_search
location
folder
persons
smart_album_filter_notice
virtual_scroll
any
find_filter
clear_find_filter
no_filters_match
color_quality
moments
tabs{find
source
technical
review
quality
subject
display
aria_label
active_count}
refine_help{hide_blinks
hide_bursts
hide_duplicates
hide_brackets
hide_panoramas
review_status
hide_rejected
manual_faces_need_review
sequence_override
favorites_only
monochrome_only
file_state}
review{decision
rejected
files
sets
bursts
duplicates
blinks
brackets
panoramas
edition
value_aria
quick
rejected_locked
rejected_locked_gone
rejected_locked_all
rating_any
rating_min
rating_range
rating_help
values{all
undecided
kept
rejected
best_frame
all_frames
hidden
shown
only_these
base_exposure
middle_frame
only_rejected
on_disk
gone}
desc{decision_all
decision_undecided
decision_kept
decision_rejected
bursts_best
bursts_all
duplicates_hide
duplicates_show
duplicates_only
blinks_hide
blinks_show
blinks_only
brackets_base
brackets_all
panoramas_middle
panoramas_all
rejected_hide
rejected_show
rejected_only
files_on_disk
files_gone
files_all}}
metric_help{score_range
aesthetic_range
quality_score_range
aesthetic_iaa_range
face_quality_iqa_range
liqe_range
qrealign_range
aesthetic_v25_range
deqa_range
face_count_range
face_quality_range
eye_sharpness_range
face_sharpness_range
face_ratio_range
face_confidence_range
composition_range
power_point_range
leading_lines_range
isolation_range
subject_sharpness_range
subject_prominence_range
subject_placement_range
bg_separation_range
moment_confidence_range
sharpness_range
exposure_range
color_range
contrast_range
saturation_range
noise_range
dynamic_range
luminance_range
histogram_range
channel_clip_highlight_range
channel_clip_shadow_range
iso_range
aperture_range
focal_range
star_rating_range
quality_tier
color_temp
hue_bucket
file_type
raw_companion}
pins{title
hint
add
remove
limit
help}
active_view{label
show
none
elsewhere}}
quality_tiers{excellent
good
fair
poor}
color_temps{warm
cool
neutral}
file_types{jpeg
raw
heif
other}
raw_companions{yes
no}
hue_buckets{red
orange
yellow
green
cyan
blue
purple
magenta}
compare{title
hint
reset_zoom
linked
independent
link_help
reference
candidate
promote
preview_loading
preview_ready
preview_failed
two_up
two_up_help
previous_candidate
next_candidate
candidate_position
remove_pane
restore
queue
queue_label
assign_hint
assign_photo
queue_total
pane_c
pane_d
assign_pane_hint
zoom_overview
rendition{thumbnail
preview
source
loading
ready
failed
fit
zoom_in
zoom_out
scale_help
limit
fit_short
sources
fallback
source_fallback}
inspection{title
magnification
shared_person
partial
help
no_correspondence
suggested_face
suggested_subject
no_crop
choose_face
manual_fallback
review_link
keyboard
toggle_help}}
clipping{badge_highlight
badge_shadow}
card_actions{title
hint
move_up
move_down
reset
open}
review_progress{title
counts
complete
start
resume
browser
show_toggle}
notices{collapsed
collapsed_plural
collapse
dismiss_all}
person_chip{name_placeholder
rename_placeholder
named
error
remove}
rating_preview{title
target
scope
observed
unknown
operation
clear
clear_plan
set_plan
boundary
whole_scope}
review_navigation{advance
help}
people_match{title
all
any
hint
limit}
tag_groups{title
hint
enter_hint
name
any
all
none
limit
invalid_name
invalid
remove
clear
help}
measurements{title
help
metric
policy
default
include_missing
missing_only
measured_only
invalid
clear}
metadata{not_recorded
lens
photo_actions
unrated
undecided}
proposal{title
replace
merge
reset
remove_named
remove
unrepresented
acknowledge
whole_view
apply
changed
load_error
fraction
effective
empty
conflict
retry
invalid}
filters_notice{message
message_plural
reset}
tile_fit{label
square
natural}
display_tips{thumbnail_size
face_outlines
hide_details
fast_scrolling
card_buttons
tooltip_mode
tile_fit
reset_display}
file_state{trashed
moved
missing}}
composition_patterns{none
center
rule_of_thirds
golden_ratio
triangle
left_right
diagonal_down
diagonal
symmetric
curved
radial
vanishing_point
pattern
fill_frame
top_bottom
surround
diagonal_up
quarter
cross}
category_names{default
portrait
group_portrait
landscape
street
macro
architecture
wildlife
aerial
concert
night
astro
art
food
sports
urban
aurora
minimalist
vehicle
long_exposure
vintage
travel
dramatic
monochrome
abstract
cinematic
human_others
(uncategorized)
weather
fashion
silhouette
portrait_bw
golden_hour
blue_hour
product
candid}
comparison{title
unavailable_commercial
category
weights
weight_sliders
total
should_be_100
save
optimize
optimized
not_enough_data
reset
preview
top_n_photos
refresh_preview
score
no_preview
snapshots
save_snapshot
snapshot_name
saved_snapshots
restore
delete
delete_not_supported
no_snapshots
correlation
weight_correlation
correlation_description
load_correlation
sample_size
weights_saved
weights_reset
snapshot_saved
snapshot_restored
scores_stale
scores_recalculated
recalculate
recalculating
error_recalculating
snapshot_deleted
error_loading_categories
error_loading_weights
error_saving_weights
error_optimizing
error_loading_preview
error_loading_snapshots
error_saving_snapshot
error_restoring_snapshot
error_deleting_snapshot
error_loading_correlation
compare_tab
compare_description
start_comparing
tie
skip
no_more_pairs
comparisons_completed
error_loading_pair
error_submitting
snapshots_description
apply_suggested
suggestions_tab
suggestions_locked_tooltip
suggestions_insufficient
top_before
top_after
top_after_hint
recompute_category
recompute_needed
weight_property
weight_current
weight_suggested
no_data_yet
error_loading_suggestions
save_tooltip
optimize_tooltip
reset_tooltip
recalculate_tooltip
recalculated
modifiers
modifiers_description
filters
filters_description
dim{aesthetic
composition
face_quality
face_sharpness
eye_sharpness
tech_sharpness
exposure
color
quality
contrast
dynamic_range
saturation
noise
isolation
power_point
leading_lines
aesthetic_iaa
face_quality_iqa
liqe
subject_sharpness
subject_prominence
subject_placement
bg_separation}
modifier{bonus
bonus_hint
noise_tolerance
noise_tolerance_hint
clipping_multiplier
clipping_multiplier_hint
skip_clipping_penalty
skip_clipping_penalty_hint
skip_oversaturation_penalty
skip_oversaturation_penalty_hint
apply_blink_penalty
apply_blink_penalty_hint}
filter{required_tags
required_tags_hint
excluded_tags
excluded_tags_hint
tags_placeholder
tag_match_mode
tag_match_mode_hint
tag_match_any
tag_match_all
has_face
has_face_hint
is_monochrome
is_monochrome_hint
is_silhouette
is_silhouette_hint
is_group_portrait
is_group_portrait_hint
face_ratio
face_ratio_hint
face_count
face_count_hint
iso
iso_hint
shutter_speed
shutter_speed_hint
focal_length
focal_length_hint
f_stop
f_stop_hint
luminance
luminance_hint
any
boolean_true
boolean_false
min
max}
validation{bonus_range
noise_tolerance_range
clipping_multiplier_range
ratio_range
non_negative
shutter_range
min_gt_max}
context{tab_label
picker_description
context_picker
default
action_stage
party_event
portrait_session
wildlife
landscape
motorsport
global_order_title
global_order_description
pinned_default_note
priorities_saved
error_loading_categories
error_saving_priorities
error_loading_contexts
promote_title
excluded_title
no_promotions
no_exclusions
delta_description
promote_description
excluded_description
add_promotion
remove_promotion
move_up
move_down
context_saved
error_saving_context
effective_order_title
overlap_title
overlap_description
overlap_column_category
overlap_column_assigned
overlap_column_matched
overlap_column_captured
overlap_empty
overlap_pairs_title
refresh_overlap
error_loading_overlap
stale_notice
recompute_now
recompute_progress
recompute_eta
recompute_done
recompute_failed
recompute_unknown
recompute_conflict
error_recompute
explainer_title
explainer_subtitle
explainer_current_category
explainer_already_in_category
explainer_no_conflicts
explainer_conflicts_title
explainer_suggestions_title
explainer_error}}
scan{title
start_button
close
get_started
loading_directories
no_directories
pick_directory
starting
running
completed
failed
idle
status_unavailable
retry_status
checking_status
start_unconfirmed
stopped
last_observed_output
status_unknown
stop_button
stop_confirm
stop_consequence
stop_unconfirmed
stopping
ended_after_stop
stages_label
count
time_left_seconds
time_left_minutes
details
added
added_plural
none_new
progress_label
total
total_plural
run_in_background
phase{gather
scoring
bursts
sequences
tagging
vec
done
moments
junk
recompute}
history{title
help
refresh
older
read_error
empty
counts
retained
completed_failures
unknown
pipeline
job_identity
states{running
completed
interrupted
failed}
stages{load
decode_timeout
score
save
composition
embedding
gpu_thread
other}}
retry{preview
title
scope
boundary
files
more_files
expiry
apply
expired
preview_error
submitted
read_receipt
unconfirmed
not_started
omissions{missing
not_file
unsupported
duplicate
raw_paired}}
step{decode
models
analyze
save}
analyze{content
quality
subject
composition
faces}
stage{find
analyze
organize}}
persons{help
manage_title
merge_suggestions
search_placeholder
clear_search
merge_action
cancel
merge_mode
delete_selected
unnamed
face_count
photo_count
rename
view_photos
delete
no_persons
error_loading
renamed
rename_error
confirm_delete_title
confirm_delete_message
deleted
delete_error
confirm_batch_delete_title
confirm_batch_delete_message
batch_deleted
confirm_merge_title
confirm_merge_message
merged
merge_error
accept_all
merge_into_this
similarity_match_hint
confirm_merge_all_message
accept
no_suggestions
batch_merged
merged_left_out
no_photos
select_merge_target
select_merge_target_desc
similarity_threshold
clear_selection
share_link
link_copied
link_copy_error
sort_count
sort_name
share
share_description
copy_link
generate_link
invalid_share_link
share_link_error
load_error
created
create_error
hidden
hide
unhide
show_hidden
hidden_done
unhidden_done
hide_error
split
split_action
split_dialog_title
split_dialog_desc
split_name_placeholder
split_select_face
no_faces
split_done
split_error
same_name_title
same_name_message
same_name_merge
find_more
find_more_title
find_more_desc
find_more_select_all
find_more_clear
find_more_select_face_detail
find_more_similarity
find_more_none
find_more_add
find_more_added
find_more_error
find_more_add_error
find_more_no_centroid
ignored_section
ignored_help
empty_hint
ignored_shown_of
ignored_more_error
find_more_too_many_unassigned
same_name_kept
same_name_this_group
name_suggestion_photos
name_suggestion_photos_plural
find_more_owners
find_more_owner_ungrouped
find_more_owner_ungrouped_help
find_more_owner_unnamed_group
find_more_owner_unnamed_group_help
find_more_owner_named
find_more_owner_named_help
find_more_from
find_more_moves_warning
find_more_strictness
find_more_very_strict
find_more_very_strict_help
find_more_strict
find_more_strict_help
find_more_normal
find_more_normal_help
find_more_loose
find_more_loose_help
find_more_very_loose
find_more_very_loose_help
find_more_strong
find_more_strong_help
find_more_possible
find_more_possible_help
find_more_matches
find_more_matches_one
find_more_select_strong
find_more_select_strong_help
find_more_similar_groups
find_more_unnamed_group
find_more_alike
find_more_merge_all
find_more_merge_named_title
find_more_merge_named_message
find_more_merge_takes_name_message
find_more_merge_error
find_more_none_closest
find_more_try_loose
find_more_include_named
find_more_fallback_ungrouped
find_more_fallback_year
find_more_year
sort_faces
sort_recent
review_queue{matches
unassigned
total
reload
preview
preview_plural
confirm_title
confirm_help
confirm
receipt
uncertain
changed
read_error
without_matches
no_suggestion
group_count
group_count_plural
select_group
choose_for
face_actions
open_photo
choose_person
skip
empty
about
help
assign_label
similarity_label
model_mismatch
matching_unavailable
receipt_details
already
missing
already_assigned
face_changed
not_person
feedback_saved
feedback_undo
suggestions_skipped}
face_update{title
scope
model
start
progress
counts
recorded_only
stop_requested
stop_confirm
stop
read_status
retry_request
refresh
recent
about
help
queued
running
completed
partial
cancelled
failed
start_unknown
read_error
model_unavailable
model_changed
job_error
stop_unknown
start_refused
redetect_receipt
redetect_counts
pending_matches
repair_matches
repaired_matches
redetect_scope
affected
redetect_warning
redetect_start
more_tools
missing_mode
review_problems
problems_count
problems_error
problem_changed
problem_unmatched
problem_identity
problem_complex
problem_geometry
problem_source
problem_failed}}
photo_faces{unassigned_face
ignore_detection
detection_ignored
change_person
name_face
name_needs_edition
find_more
not_person
find_more_group
not_group
view_photos
view_group_photos
use_picture
use_group_picture
picture_set
unassign_error
box_mode_off
box_mode_hover
box_mode_always}
person_selector{create_new
ordering_hint
face_count
face_count_one}
slideshow{start
close
play
pause
next
prev
duration
duration_label
counter
fullscreen}
albums{list_load_error
no_matches
no_search_matches
save_error
delete_error
help
title
create
empty
name
description_label
add_photos
photos_added
save_smart
save_smart_tooltip
smart_album
smart_tooltip
confirm_delete_title
confirm_delete_message
share
share_description
share_link
link_copied
revoke_share
copy_link
generate_link
photos_count
delete
scenes
cull
edit
search
clear_search
sort_by
sort_recent
sort_name
sort_photos
filter_type
type_all
type_manual
type_smart
invalid_share_link
share_link_revoked
load_error
portfolio
recipient_policy
share_smart_scope
share_manual_scope
share_access_policy
share_proofing_on
share_proofing_off
share_data_disclosure
share_metadata_disclosure
share_private_exclusions
open_recipient_view
share_operation_error
reload_recipient_policy
creation{help
manual
smart}
scoring_context{action
dialog_title
description
label
suggested_hint
apply_suggestion
conflict_warning
manual_skipped_note
membership_note
saved_success
cleared_success
clear_button
empty_warning
recompute_prompt
recompute_button
recompute_skip
recomputing
recompute_done
recompute_failed
recompute_busy
close}
rules{smart
manual
temporary
saved
working
any
smart_hint
manual_hint
presentation
unsupported
invalid
reset
preview
confirm
save
conflict
success
failed
uncertain
reload
person_fallback}}
critique{overlay_show
overlay_hide
overlay_error
title
close
category_reason
breakdown
metric
value
weight
contribution_label
strengths
weaknesses
suggestions
distortions
vlm_title
vlm_loading
vlm_refresh
error_fallback
current_formula
stored_score
calculation_note
adjustments
different_score
calculation_unavailable
advisories
cached_commentary
stored_unavailable
generate_action
translate_action
breakdown_note
metrics{aesthetic
tech_sharpness
face_quality
eye_sharpness
face_sharpness
comp_score
exposure_score
color_score
contrast_score
isolation_bonus
noise_sigma
dynamic_range_stops
leading_lines_score
power_point_score
aesthetic_iaa
face_quality_iqa
liqe_score
subject_sharpness
subject_prominence
subject_placement
bg_separation
mean_saturation
mean_luminance
form_symmetry
form_balance
form_edge_entropy
form_fractal
color_harmony
aesthetic_v25
qrealign_score
deqa_score}
suggestion{aesthetic
tech_sharpness
face_quality
eye_sharpness
face_sharpness
comp_score
exposure_score
color_score
contrast_score
noise_sigma
dynamic_range_stops
leading_lines_score
subject_sharpness
subject_prominence
bg_separation
liqe_score
isolation_bonus
form_symmetry
form_balance
form_edge_entropy
form_fractal
color_harmony}
distortion{motion_blur
defocus_blur
white_noise
impulse_noise
jpeg_artifacts
oversharpening
low_contrast
overexposure
underexposure
color_cast
oversaturation
desaturation
banding
pixelation
haze
chromatic_aberration}
skin_cast{green
magenta
blue
yellow}
reason{default
classified_as
matched_generic
face_ratio
face_count
monochrome
silhouette
tags
luminance
long_exposure
rejected_header
override
mismatch{required_tags
excluded_tags
has_face
has_face_false
is_monochrome
is_monochrome_false
is_silhouette
is_silhouette_false
is_group_portrait
is_group_portrait_false
face_ratio_min
face_ratio_max
face_count_min
face_count_max
luminance_min
luminance_max
shutter_speed_min
shutter_speed_max
iso_min
iso_max
focal_length_min
focal_length_max
f_stop_min
f_stop_max
no_value}}
penalty{blink
skin_tone}
stored_state{missing
invalid}
unavailable_reason{missing_scoring_inputs
normalization_snapshot_unavailable
invalid_scoring_inputs}
normalization_basis{persisted_percentiles
stored_metrics}}
culling{title
exclude_rejected
no_bursts
group_progress
confirm
skip
auto_select_all
keep_required
confirm_tooltip
skip_tooltip
auto_select_all_tooltip
confirmed
previous
next
error_loading
error_confirming
error_auto_select
assistant_changed
burst_groups
similar_groups
similarity_threshold
burst_help
similar_help
help_text
type_burst
type_similar
confirm_all
confirmed_badge
photos
photos_shown_of
threshold_hint
threshold
load_more
view_detail
cancel_pass
cancel_restore
darkroom
all_categories
filter_category
weight_remaining
weight_ready
weight_remaining_tooltip
weight_ready_tooltip
strictness
strictness_tooltip
exit_scene
scene_complete
next_scene
last_scene
scope
scope_whole_library
scope_whole_album
loupe
loupe_hint
darkroom_loupe
darkroom_loupe_hint
my_taste_trained
my_taste_learning
my_taste_tooltip
face_grid_title
face_badge_expression
face_eyes_min
face_eyes_min_tooltip
face_smile_min
face_smile_min_tooltip
face_size
face_size_tooltip
subject_grid_title
subject_sharpness
key_person
key_person_tooltip
darkroom_tooltip
stack_group
error_external_changes
compare{single
2up
4up}
sort{label
easiest
redundant
best
recent
needs_comparisons
chronological
ascending
descending
tooltip}
profiles{custom
balanced
wedding
sports
concert
wildlife}
auto_cull{button
tooltip
title
updating
summary
highlights_name
trim_brackets
trim_brackets_hint
trim_brackets_none
apply
applied
error
empty
suggested
suggested_tooltip
preview_updated
policy_label
preserve
replace
policy_help
existing_summary
consequences
existing_overflow
group_plan
group_existing
unchanged
highlights_option
preview_changed
apply_uncertain
refresh_preview}
date_range{label
last_7_days
last_30_days
this_year
last_year
custom
all_dates
start
end
empty
plan_empty}
reason{best
eyes_closed
soft
expression
lower_aesthetic
lower_overall
near_duplicate
better_shot}
lightbox{navigate
keep
reject
kept
rejected
undecided}
swipe{keep
reject
hint
hint_dismiss
kept
rejected}
shortcuts{page_title
darkroom_title
select
open
navigate
keep
reject
confirm_next
zoom
peaking
grid
close}
lookalike{alike
same_content
apart_seconds
apart_minutes
apart_hours
apart_days
same_camera
kept_earlier}
group_by{label
all
bursts
similar
lookalikes
scenes
brackets
panoramas
hdr_panoramas
tooltip}
cull_style{tooltip
loading
error}
peaking{label
tooltip
help}
legend{label
tooltip}
grid{label
tooltip
off
thirds
golden}
bracket{label
hint
correct_tooltip
mark_action
not_a_ladder}
panorama{label
hdr_label
hint
correct
correct_tooltip
not_a_panorama
relabel_plain
relabel_hdr
clear_correction
pending
pending_tooltip
corrected
correction_failed
rerun_banner
rerun_running
rerun_done
rerun_failed
rerun_unknown
rerun_busy}
group_reason{burst
burst_seconds
burst_minutes
similar_percent
photo_count
bracket_span
frame_count
moment}
plan{banner
exit
suggestion
differs
accepted
suggest_keep
suggest_reject
accept_keep
accept_reject
oversize
out_of_date
replan_flips_dropped}
comparison{choose_pane
assign_hint
assign_photo}
workspace{clean
filmstrip
closeups
link
reject_all
reject_all_title
reject_all_body
restore
reject_sequence_title
reject_sequence_body
reject_sequence_confirm}}
scenes{title
subtitle
empty
photos
cull_this_scene
album
whole_library
loupe
loupe_hint
best
load_more
load_error}
common{dismiss}
memories{title
tooltip
empty
years_ago
years_ago_plural
no_memories
photos_count}
caption{title
generate
generating
unavailable}
timeline{help
title
empty
years_title
months_title
all_years
no_photos_month
photos_count
scope_help
open_range
empty_range
all_dates
photo_feed
calendar
jump_month
newest_first
oldest_first
view_day
preview_count
load_failed
retry
log_scale
density_years
density_months
density_days
period_count
density_keyboard
density_unit
density_weeks
dates
density_show
density_hide
range_draft
density_days_short
density_months_short
density_weeks_short
scrub_hint
scrub_range_hint}
folders{help
title
empty
root
photos_count
find_folder
filter_gallery
scope_label
scope_clear
load_error{message}}
albums_sharing{share
copy_link
link_copied
revoke_share
shared_album
invalid_link}
auto_albums{auto_generate
auto_generate_confirm
auto_generating
auto_generated
error_generating
settings_title
min_photos
time_gap
embedding_threshold}
tag_names{painting
statue
drawing
cartoon
anime
stars
milky_way
galaxy
nebula
astrophotography
pedestrian
documentary
urban_culture
insect
butterfly
flower
dewdrop
crystal
texture_macro
pollen
animal
bird
marine
reptile
primate
motion
athlete
competition
action_sport
dance
building
interior
historic
modern_arch
bridge
city
texture
mural
city_lights
moonlight
neon
fog
rain
snow
storm
mountain
beach
forest
sunset
water
sky
reflection
sunrise
valley
meadow
waterfall
glacier
bokeh
surreal
flat_lay
portrait_tag
wedding}
capsules{title
intro
empty
loading
journey_title
faces_of_title
seasonal_title
golden_title
color_story_title
this_week_title
season_spring
season_summer
season_autumn
season_winter
time_golden_morning
time_morning
time_midday
time_afternoon
time_golden_evening
time_night
mood_vibrant
mood_muted
visual_story
focal_ultra_wide
focal_wide
focal_standard
focal_portrait
focal_telephoto
focal_super_telephoto
photos_count
play
next_capsule
type_journey
type_faces_of
type_seasonal
type_golden
type_color_story
type_this_week
monthly_title
yearly_title
camera_title
tag_title
type_monthly
type_yearly
type_camera
type_tag_collection
lens_title
camera_lens_title
day_of_week_title
week_title
person_year_title
type_lens
type_camera_lens
type_day_of_week
type_week_of_year
type_person_year
tag_year_title
camera_year_title
type_tag_year
type_camera_year
person_lens_title
location_title
best_aesthetic_title
best_iaa_title
best_composition_title
best_sharpness_title
cross_title
score_per_dim_title
person_pair_title
best_face_quality_title
save_as_album
saved_as_album
load_error
seeded_time_title
seeded_similar_title
seeded_person_title
seeded_tag_title
seeded_location_title
seeded_location_place_title
seeded_mood_title
progress_title
color_palette_title
rare_pair_title
date_from
date_to
type_location
type_person_pair
type_seeded
type_progress
type_color_palette
type_rare_pair
type_year
type_month
type_week
type_tag
type_score_aesthetic
type_score_iaa
type_score_composition
type_score_sharpness
type_score_face_quality
type_camera_month
type_lens_year
type_lens_month
type_tag_month
type_person_month
type_person_lens
type_person_camera
type_person_tag
type_score_aesthetic_person
type_score_aesthetic_camera
type_score_aesthetic_year
type_score_aesthetic_lens
type_score_iaa_person
type_score_composition_person
type_score_composition_camera
type_score_sharpness_camera
type_score_sharpness_lens
type_score_face_quality_person
journey_title_destination
composition_title
focal_range_title
category_title
time_of_day_title
star_rating_title
type_composition
type_focal_range
type_category
type_time_of_day
type_star_rating
type_composition_camera
type_composition_year
type_focal_range_category
type_focal_range_year
type_category_year
type_category_camera
favorites_year_title
favorites_season_title
type_favorites
regenerate}
map{help
title
no_gps
tiles_unavailable
photos_count
cluster_photos
score
date_from
date_to
no_gps_title
no_gps_folder_title
no_gps_hint
basemap
basemap_osm
basemap_custom
load_failed}
photo_detail{actual_pixels
file_shown
retry_face_boxes
retry_object_boxes
copy_image
copy_image_done
copy_image_failed
back
download
downloading
edit_location
add_location
gps_click_to_place
gps_clear
caption
no_caption
persons
quality
composition
saliency
technical
exif
tags
rating
generate_caption
edit_caption
caption_edit_title
caption_error
translating_caption
location
social_crop
analysis
details
unassigned_faces
tag_refine_collection
tag_search_library
add_caption
capture_settings
labelled_value
inspection{title
help}
collection{previous
next
title
position
show
hide
resize
loaded
more
previous_loaded
next_loaded}
set{ev_span
kind_duplicate
open_in_gallery
files_count
files_count_plural
count_help
member_position}
ai_edit{badge
badge_short}
made_from{sources
sources_plural
used_in
used_in_plural}
delete{button_label
confirm_title
confirm_body
confirm_body_with_companion
confirm_body_with_siblings
confirm_body_bracket_refused
include_companions
include_siblings
success
error}
gps{online_query
online_notice
osm_attribution
opens_new_tab
online_search
online_disabled
online_loading
online_empty
online_results
online_results_plural
online_results_label
online_error
preview_hint
search
loading
retry
saved
name
rename
delete
no_places
recent
map_unavailable
latitude
longitude
invalid_coordinates
save_place
updating
load_error
place_error
save_error
use_file_location
batch_title
only_missing
preview_batch
batch_preview
batch_preview_plural
batch_applied
batch_applied_plural
batch_error
batch_limit
batch_hint
maps_link
maps_go
maps_hint
maps_resolving
maps_moved
maps_unrecognized
maps_unreachable
maps_pick
osm_pick}
distribution{scope
library
category
open
scoped_range
scoped_top_in_range
top
range
top_in_range}
assessment{title
score
measurements
explanation
unavailable
unavailable_help
group_pick
group_pick_help
help
not_applicable
face_iqa_declined_help}
rendition{edited
pending
attempt_failed
note
base_render
edited_failed
source_failed
show_info}
remove_catalog{title
action
confirm
result
bracket_refused
confirm_plural
result_plural}}
manual_tags{title
tag_label
hint
add
add_action
remove_action
remove_tag
manual
error
already_present
batch{target
ownership
view_scope
explicit_scope
more
observed
complete
sample
preview
add_preview
remove_preview
progress
uncertain
edit
saving
retry
tag_list
tag_list_hint
replace
clear
replace_preview
clear_preview
replace_boundary
recheck
captured_view_scope
applied
applied_plural
empty_state}}
album_tags{group
content_group
label
set_label
photographer_label
mark_hint
mark_preview
unmark_preview
mark_only
mark_updated
ai_name
added}
photo{category_override{menu_tooltip
set_action
clear_action
dialog_title
label
success
cleared
explainer_toggle
target_category_label
target_category_hint}}
download{type_original
type_raw}
export{action
title
description
mode_sidecars
mode_copy
mode_symlink
overwrite
overwrite_hint
target_dir
running
done
failed
lightroom{title
description
download
downloading
pending_corrections
download_failed
import
importing
invalid_json
imported
import_failed}
jobs{running
completed
cancelled
failed
interrupted
progress
counts
close
close_hint
cancel
cancelling
cancel_hint
retry
retry_hint
refresh
recent
none
read_failed
partial
workspace_title
workspace_hint
receipt_id
validating
errors{metadata_repair
metadata_repair_photo
write_failed
exiftool_upgrade
stopped
preview_changed
unrestorable_date}}
preview{companions
help
guarantees
title
summary
unavailable
existing
unchanged
unchanged_note
companion
metadata
rating
decision
keywords
faces
faces_omitted
previous
next
uncertain
check_receipt
change
confirm
action
color_label
hierarchical_keywords}}
undo{action
restored
restore_failed
history_undone
history_redone
history_nothing_to_undo
history_nothing_to_redo
history_undo_unknown
history_redo_unknown
history_more
history_show}
cull{action
title
selected
copy_keeps
move_rejects
trash_all_rejects
all_rejects_scope
all_rejects_limit
trash_rejects
trash_disabled
trash_missing_pkg
target_dir
include_companions
include_sequence_siblings
excluded_by_state
sequence_siblings
nothing_matched
preview
apply
cancel
partial_error
done
error
delete_action
delete_confirm_title
delete_confirm_body
delete_partial_result
delete_failed
delete_disabled_view_scope_tooltip
remove_missing_rows
preview_error
open_gallery
file_preview{title
help
back
unavailable
enlarge
pages
previous
next
range
trash
trash_one
undo_reject
undo_reject_label
undone
undo_failed
companions_one
companions
stat_photos
stat_files
stat_size
position
previous_photo
next_photo
reject_again}
gone{title
help
mark
marked_one
marked
failed
unconfirmed_one
unconfirmed}}
shortcuts{title
navigate
navigate_set
open_detail
toggle_select
select_all
clear_selection
context_menu
show_help
close
section_gallery
section_detail
section_comparison
section_global
section_slideshow
play_pause
rate
reject
favorite
focus_search
toggle_filters
toggle_layout
comp_left_wins
comp_right_wins
keymap_hint
press_key
reset_keys
key_in_use
key_reserved
stack
quick_stack
actual_pixels
undo
redo
unassigned
keymap_title
group_select
details_panel
tooltip_place
hide_bursts
show_hidden
face_boxes
swap_edit
set_previous
set_next
go_to
extend_selection
page_move
palette
palette_empty
results
results_plural
global_note
with_key}
pwa{update_available
reload}
moments{uncertain}
proofing{load_error
client_picks
no_picks
picks_count
picks_count_plural
pick
unpick
comment
comment_placeholder
pin_prompt
pin_label
pin_invalid
name_prompt
name_label
start
skip
save_error}
junk{help
empty
empty_command_hint
all_kinds
keep
keep_hint
reject
reject_hint
reject_explanation
reject_all
confirm_reject_all_title
confirm_reject_all_message
kept
rejected
rejected_bulk
load_more
load_error
decision_error
candidates
candidates_plural
empty_kind
kinds{screenshot
document
receipt
meme
slide}}
social_export{presets{square
portrait_4x5
story_9x16}
source{saliency
faces
center}}
portfolio{title
description
gallery_title
target_dir
include_captions
export
cancel
done
error}
updates{available
view}
panorama{settings{tab_label
intro
enabled
min_frames
min_frames_hint
min_drift
min_drift_hint
max_gap_seconds
max_gap_hint
hdr_span
hdr_span_hint
save
redetect
redetect_tooltip
saved
save_failed
redetect_started
redetect_failed}}
histogram{unavailable
retry
mode{label
luminance
rgb
red
green
blue}
clipping{shadow
highlight}
provenance{stored
thumbnail
note}}
manual_faces{same_person_overlap
title
instructions
unavailable
preview
coordinates
choose_person
remark
add
saved
unnamed
needs_review
edit
remove
empty
close
left
top
right
bottom
save_failed
reload
refresh_failed
detected_overlap
mark_kind
kind_face
kind_object
object_instructions
object_label
object_placeholder
objects
objects_empty}
assistant_activity{chip
title
empty
unknown_tool
photo_one
photo_other
show_photos
tools{add_tags
album_add_photos
album_remove_photos
apply_weights
assign_faces
auto_cull
batch_set_favorite
batch_set_rating
batch_set_rejected
clear_category_override
clear_sequence_override
confirm_culling_groups
create_album
cull_apply
delete_photos
export_metadata
junk_clear
junk_reject
override_categories
override_category
override_sequence
recompute_scores
remove_tags
restore_weight_snapshot
set_caption
set_annotations
clear_annotations
set_favorite
set_rating
set_rejected
start_scan
create_photo_stack
update_photo_stack
unstack_photos
import_ai_edit
link_made_from
update_person
create_person
unassign_faces
merge_persons
delete_person
set_location
set_capture_dates
reset_from_file
update_album
delete_album
undo_change}
ui{ui_navigate
ui_set_gallery_filters
ui_open_photo
ui_open_album
ui_show_photos
ui_select_photos
ui_clear_selection
ui_next_page
ui_show_culling_group
ui_show_culling_plan
ui_suggest_culling
ui_show_comparison}}
assistant_access{label
on
off
locked
allow
stop
turned_on
turned_off
failed
account_on
account_off}
review{all
kept
rejected
keep
reset
updated
shortcut}
capture_date{title
invalid
counts
samples
photo
before
after
error
reset_hint
use_file
preview
apply
hint
mode_shift
mode_exact
mode
direction
earlier
later
days
hours
minutes
seconds
unit_d
unit_h
unit_min
unit_s
quick
summary_earlier
summary_later
exact_label
reference
exact_label_set
invalid_set
summary_set
corrected_time
camera_time
camera_time_unknown
offset_tooltip
already_corrected
already_corrected_one}
organization_history{title
hint
gps
date
review
logical_review
revert
reverted
empty
part
success
conflict
unavailable
error
manual_gps
capture_date
manual_date
stars
favorite
rejected
kept
yes
no
unknown
photo_count
field
entry_action
stack
limits_title
limits
reload
preview_action
restore_preview
superseded
unavailable_photos
stays_reviewed
too_large
too_old
restore_preview_plural
photo_changes
open_photo
various
unchanged
decision}
stacks{review_help
loaded
more_may_follow
continue_editing
manual_empty
reject_focused
reject_excluded
reject_count
reject_help
manual_help
back_gallery
stack_cover
invalid_scope
suggestions
suggestions_empty
suggestion_duplicate
suggestion_edit_members
suggestion_skip
suggestion_skip_group
suggestions_error
suggestions_reload
previous
next
browse_position
manage
manage_short
title
create
hint
member_count
member_count_plural
open_member
open_member_at_position
cover_for
cover
move_up
move_down
remove
add_selected
add_selected_plural
select_all
unstack
read_only
dissolve_hint
error
conflict
unavailable
reload
saved
expand_all
collapse
folded_scope
explicit_only
badge
badge_filtered
stack_id
position
stacked
suggestion_skipped
stack_failed
suggestion_failed
regroup_policy
regroup_combine
regroup_selected
regroup_combine_hint
regroup_selected_hint
regroup_counts
regroup_extra
regroup_extra_plural
regroup_focus
regroup_focus_cover
regroup_sources
regroup_moved
regroup_retained
regroup_singleton
regroup_absorbed
regroup_retry
regroup_limit
regroup_minimum
regroup_summary}
immich_diagnostics{title
read_only
configuration
configured
not_configured
mapping_rules
mapping_sample
sample_hint
last_push
unknown
version
stack_version_ok
stack_version_old
not_checked
connected
access_denied
unreachable
invalid_response
invalid_config
failed
refresh
test}
metadata_sources{title
personal
catalog
local
xmp
unrecorded
typed
shared_tags
no_tags
date_override
gps_override
tag_limit
failed
help_title
help
field
value
source
all_fields
all_tags}
related_files{title
photo
raw
jpeg
xmp_full
xmp_basename
xmp_fallback
acr
dtdata
available
missing
unavailable
link
indexed
raw_download
unchecked
multiple_raw
basename_unverified
failed
help_title
help
multi_user_scope}
keyword_catalog{title
search
find
error
count
manage_named
manage
reload
next
previous
target
preview
targets
rename_preview
remove_preview
uncertain
changed
help
boundary
literal}
keyword_hierarchy{title
error
expand
filter
empty
more
unavailable
help
help_label
edit{add_path
operation
name
parent
root
levels
selection
applying
before
after
summary
spelling
boundary
preview
uncertain
help
assign
remove
rename
move
delete_branch
error
scope_changed
changed
help_label}}
macos_app{onboarding{welcome_title
welcome_body
welcome_private
continue
back
skip
open_facet
step_of}
this_mac{title
body
chip
memory
disk
free_gb
gpu
gpu_after_setup
gpu_ok
gpu_cpu
models_note
low_disk}
folders{title
body
none
add
photos_note}
setup{title
body
downloaded
phase_environment
phase_library
phase_check
done_gpu
done_cpu
failed
failed_generic
error_no_space
error_busy
error_download
error_library
error_check
retry}
ready{title
body
scan_now
menu_note
no_folders}
menu{open
add_folder
scan_all
scanning
setup_window
show_logs
copy_diagnostics
restart
quit
check_updates
install_update
updating}
status{stopped
starting
running
scanning
scanning_count
setting_up
setting_up_percent
setup_failed
error}
server{no_port
no_answer
crashed
not_running
open_from_menu}
scan{no_folders}
install{dmg_title
dmg_body
copy
quit
move_title
move_body}
update{available_title
available_body
install
later
open_page
not_writable
up_to_date_title
up_to_date_body
check_failed
install_failed
no_download
bad_checksum
bad_app
scan_running
scan_status_unavailable
viewer_busy}}
library_upgrade{intro
running
waiting
no_space
lock_folder
failed}
photo_annotations{title
show
hide
retry
other_shape
shown_count
show_scores
show_members
score
reset}
addons{title
help
guide
off
refused_unlock
refused_local
load_failed
empty
version
may
open
open_in
tokens
no_token
locked
needs_editor
token_for
token_once
capped
outdated
revoke_title
revoke_message
gone
gone_hint
gone_locked
refused_folders
badge
permission{photos_read
gps_write
dates_write
ratings_write
tags_write
annotations_write
made_from_write
captions_write
albums_write
sets_write}}`;

function expand(tree: string): I18nKeys {
  const root: Record<string, unknown> = {};
  const open = [{ node: root, prefix: '' }];
  for (const [token] of tree.matchAll(/[^\s{}]+\{?|\}/g)) {
    const { node, prefix } = open[open.length - 1];
    if (token === '}') {
      open.pop();
    } else if (token.endsWith('{')) {
      const name = token.slice(0, -1), child: Record<string, unknown> = {};
      node[name] = child;
      open.push({ node: child, prefix: `${prefix}${name}.` });
    } else {
      node[token] = prefix + token;
    }
  }
  return root as unknown as I18nKeys;
}

export const I18N = expand(TREE);

/** Returns {@link I18N}; use it to initialize class fields -- see the header comment above. */
export function i18nKeys(): I18nKeys {
  return I18N;
}
