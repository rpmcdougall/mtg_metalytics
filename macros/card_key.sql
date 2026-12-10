{#- Card join key (D27 follow-up): lower-case front face of a DFC / split card name.
    Sources spell split cards "Wear // Tear" or "Wear/Tear"; both become 'wear'. A few real card
    names contain a slash that isn't a ' // ' face break; they're listed and keep their full name.
    tests/test_card_colors.py fails if a Scryfall refresh adds one that
    isn't listed. -#}
{% macro card_key(name) -%}
{%- set SLASH_NAMES = ['sp//dr, piloted by peni', 'summon: choco/mog'] -%}
lower(trim(case
    when lower(trim({{ name }})) in ({% for n in SLASH_NAMES %}'{{ n }}'{{ ", " if not loop.last }}{% endfor %}) then {{ name }}
    else regexp_split_to_array({{ name }}, '\s*//?\s*')[1]
end))
{%- endmacro %}
