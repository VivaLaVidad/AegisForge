"""Audit-only player using the same game actions as the HUD."""

def step(sess):
    if sess.phase == "PLAYER_TURN":
        if sess.flying_card is not None or sess.hero_dash is not None:
            return
        enemies = sess._living_enemies()
        if not enemies:
            return
        if sess.forge_charge >= 3:
            sess.unleash_forge_ultimate()
            return
        choices = []
        for i, cid in enumerate(sess.hand):
            card = sess.catalog[cid]
            cost = int(card.get("cost", 0))
            if cost > sess.energy:
                continue
            for enemy in enemies:
                preview = sess.preview_card_on_enemy(card, enemy, hand_idx=i)
                damage = preview["est_dmg"]
                shield = int(card.get("shield", 0))
                lethal = damage >= enemy["hp"] + enemy.get("shield", 0)
                score = damage + shield * (1.3 if sess.hero_shield < 12 else .3)
                score += 18 if lethal and damage else 0
                score += 4 if card.get("apply_status") == "TEMPER" else 0
                score /= max(1, cost)
                if score > 0:
                    choices.append((score, i, enemy))
        if choices:
            _, i, target = max(choices, key=lambda item: item[0])
            sess._play_card(i, target)
        else:
            sess.end_player_turn()
    elif sess.phase == "HEX_CHOICE" and sess.hex_choices:
        sess._pick_hex_augment(0)
    elif sess.phase == "REWARD":
        if sess.reward_choices:
            idx = max(range(len(sess.reward_choices)), key=lambda i: (
                int(sess.catalog.get(sess.reward_choices[i], {}).get("damage", 0)) +
                int(sess.catalog.get(sess.reward_choices[i], {}).get("shield", 0))))
            sess._pick_reward(idx)
        else:
            sess._pick_reward(-1)
    elif sess.phase == "ACT_MAP":
        nodes = [sess._find_act_node(n) for n in sess.get_reachable_node_ids()]
        nodes = [n for n in nodes if n]
        if nodes:
            priority = {"REST": 0 if sess.hero_hp < sess.hero_max_hp * .75 else 4,
                        "EVENT": 1, "SHOP": 2, "COMBAT": 3, "ELITE": 5, "BOSS": 0}
            sess.enter_act_node(min(nodes, key=lambda n: (priority.get(n["type"], 9), n["id"]))["id"])
    elif sess.phase == "REST":
        sess.handle_rest_choice(0)
    elif sess.phase == "EVENT_CHOICE" and sess.current_event:
        sess._pick_event_option(0)
    elif sess.phase == "SHOP":
        sess.handle_shop_action("LEAVE")
    elif sess.phase == "DECK_PICK" and sess.master_deck:
        sess.handle_deck_pick(0)
