from types import SimpleNamespace as NS

from app.plain_terms import tips


def _step(goal="", ui=(), how=()):
    return NS(goal=goal, actions=[NS(ui_element=u) for u in ui], how_to=[NS(text=h) for h in how])


def test_output_dot_is_explained_from_how_to_or_target_name():
    assert any("small circle at the bottom" in t for t in tips(_step(how=["Hold Alt and click on an output dot of one node."])))
    assert any("small circle at the bottom" in t for t in tips(_step(ui=["Node Output"])))


def test_skeleton_toolbar_control_says_how_to_get_the_toolbar_back():
    t = tips(_step("Understand Skeleton Joint Placement modes", ui=["Joint Placement"]))
    assert any("press Enter" in x and "Merge" in x for x in t)


def test_tab_menu_tip_and_no_tips_for_a_plain_step():
    assert any("press Tab" in x for x in tips(_step(ui=["Tab Menu"])))
    assert tips(_step("Rotate the view", ui=["Scene View"])) == []


def test_a_step_that_only_points_gets_the_pointing_tip_but_a_named_one_does_not():
    from app.plain_terms import points_at
    pointing = NS(goal="Parent it", actions=[], evidence=["we can do the same thing with this bone"], how_to=[])
    named = NS(goal="Parent it", actions=[], evidence=["select the knee bone"], how_to=[NS(text="x", support="shown", evidence="this bone is selected")])    # the model's own picture words do not count
    assert points_at(pointing) and any("paused" in t for t in tips(pointing))
    assert not points_at(named) and not any("paused" in t for t in tips(named))
