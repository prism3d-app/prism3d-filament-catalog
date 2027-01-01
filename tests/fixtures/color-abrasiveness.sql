-- One color for each answer color_abrasiveness can give, and each way it gives none, to load into the
-- tables of src/catalog/export/catalog.sqlite.sql. Prism3D tests its reader with this too. Every name is
-- made up. tests/test_abrasiveness.py works out the same rows from the colors and what sources say.
INSERT INTO sources(id, name, license, url, credit) VALUES
  ('maker', 'Makers'' technical data sheets', 'MIT', 'https://example.com', 'makers'),
  ('ofdb', 'Open Filament Database', 'MIT', 'https://example.com', 'ofdb'),
  ('openprinttag', 'OpenPrintTag', 'MIT', 'https://example.com', 'openprinttag');
INSERT INTO brands(id, name, origin) VALUES ('acme', 'Acme', 'ofdb');
INSERT INTO types(id, name, base, trait) VALUES
  ('pla', 'PLA', 'PLA', NULL),
  ('matte-pla', 'Matte PLA', 'PLA', 'Matte'),
  ('petg-cf', 'PETG-CF', 'PETG', 'CF'),
  ('pa12', 'PA12', 'PA12', NULL);
INSERT INTO filaments(id, brand_id, name, material, type_id, origin) VALUES
  ('plain', 'acme', 'Basic PLA', 'PLA', 'pla', 'ofdb'),
  ('fiber', 'acme', 'PETG-CF', 'PETG', 'petg-cf', 'ofdb'),
  ('special', 'acme', 'Special PLA', 'PLA', 'pla', 'ofdb'),
  ('matte', 'acme', 'Matte PLA', 'PLA', 'matte-pla', 'ofdb'),
  ('nylon', 'acme', 'PA12', 'PA12', 'pa12', 'ofdb'),
  ('unplaced', 'acme', 'Mystery', 'Secret blend', NULL, 'ofdb');
INSERT INTO colors(id, filament_id, name, traits, origin) VALUES
  ('says-abrasive', 'special', 'Armor', '["abrasive"]', 'ofdb'),
  ('says-not-abrasive', 'special', 'Galaxy', '["glitter"]', 'ofdb'),
  ('expected-not', 'plain', 'Red', '[]', 'ofdb'),
  ('expected-fiber', 'fiber', 'Black', '[]', 'ofdb'),
  ('expected-stone', 'special', 'Terracotta', '["contains_stone"]', 'ofdb'),
  ('expected-metal', 'special', 'Statue', '["contains_bronze"]', 'ofdb'),
  ('expected-wood', 'special', 'Oak', '["contains_wood"]', 'ofdb'),
  ('expected-glow', 'special', 'Night', '["glow"]', 'ofdb'),
  ('unknown-look', 'special', 'Grey', '["imitates_stone"]', 'ofdb'),
  ('unknown-name', 'plain', 'Copper', '[]', 'ofdb'),
  ('unknown-matte', 'matte', 'Black', '["matte"]', 'ofdb'),
  ('unknown-nylon', 'nylon', 'Natural', '[]', 'ofdb'),
  ('unknown-base', 'unplaced', 'Red', '[]', 'ofdb'),
  ('unknown-disagree', 'special', 'Duel', '["abrasive"]', 'ofdb'),
  ('unknown-which-product', 'plain', 'Black', '[]', 'ofdb'),
  ('turned-off', 'plain', 'Blue', '[]', 'ofdb');
-- Another source's id for a color finds the color's own answer.
INSERT INTO color_aliases(alias, color_id, source) VALUES ('tag-armor', 'says-abrasive', 'openprinttag');
INSERT INTO color_abrasiveness(color_id, abrasive, basis, source, rule, url, quote) VALUES
  ('says-abrasive', 1, 'database', 'ofdb', NULL, NULL, NULL),
  ('says-not-abrasive', 0, 'maker', 'maker', NULL, 'https://example.com/galaxy.pdf', 'Not abrasive to the nozzle'),
  ('expected-not', 0, 'rule', NULL, 'abrasiveness/1', NULL, NULL),
  ('expected-fiber', 1, 'rule', NULL, 'abrasiveness/1', NULL, NULL),
  ('expected-stone', 1, 'rule', NULL, 'abrasiveness/1', NULL, NULL),
  ('expected-metal', 1, 'rule', NULL, 'abrasiveness/1', NULL, NULL),
  ('expected-wood', 1, 'rule', NULL, 'abrasiveness/1', NULL, NULL),
  ('expected-glow', 1, 'rule', NULL, 'abrasiveness/1', NULL, NULL),
  -- Its variant only turns off its filament's trait: the rule's answer, and no source's.
  ('turned-off', 0, 'rule', NULL, 'abrasiveness/1', NULL, NULL);
