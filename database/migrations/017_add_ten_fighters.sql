INSERT INTO fighters(name,description,rarity,base_health,base_attack,is_available)
VALUES
('Байрон','Саппорт с ядовитыми и исцеляющими дротиками.','epic',175,7,TRUE),
('Лу','Многоударный боец, накапливающий заморозку.','epic',225,9,TRUE),
('Наджия','Пронзающий саппорт и призыватель змей.','epic',235,10,TRUE),
('Винс','Улучшаемый боец, накапливающий мотыльков.','epic',230,20,TRUE),
('Спайк','Массовый саппорт с лечением.','legendary',230,30,TRUE),
('Вольт','Подвижный улучшаемый боец.','legendary',240,28,TRUE),
('Честер','Улучшаемый многоударный боец со случайными эффектами.','legendary',195,10,TRUE),
('Вайт','Саппорт с облачной защитой.','epic',170,1,TRUE),
('Айси','Призыватель снежной турели.','epic',190,13,TRUE),
('Скай','Подвижный боец с ледяными прыжками.','epic',235,26,TRUE)
ON CONFLICT(name) DO UPDATE SET
 description=EXCLUDED.description, base_health=EXCLUDED.base_health,
 base_attack=EXCLUDED.base_attack, is_available=TRUE;
