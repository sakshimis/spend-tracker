-- Categories and common merchants. Safe to run more than once.

INSERT INTO categories (name) VALUES
  ('Food Delivery'), ('Groceries'), ('Travel'), ('Shopping'),
  ('Bills and Utilities'), ('Entertainment'), ('Fuel'), ('Health'), ('Other')
ON CONFLICT (name) DO NOTHING;

INSERT INTO merchants (name, upi_vpa, category_id)
SELECT m.name, m.vpa, c.id
FROM (VALUES
  ('Swiggy',          'swiggy@ybl',        'Food Delivery'),
  ('Zomato',          'zomato@hdfcbank',   'Food Delivery'),
  ('Dominos',         'dominos@axisbank',  'Food Delivery'),
  ('Blinkit',         'blinkit@ybl',       'Groceries'),
  ('Zepto',           'zepto@icici',       'Groceries'),
  ('BigBasket',       'bigbasket@hdfcbank','Groceries'),
  ('DMart',           'dmart@sbi',         'Groceries'),
  ('Uber',            'uber@axisbank',     'Travel'),
  ('Ola',             'ola@ybl',           'Travel'),
  ('IRCTC',           'irctc@sbi',         'Travel'),
  ('IndiGo',          'indigo@icici',      'Travel'),
  ('Rapido',          'rapido@ybl',        'Travel'),
  ('Amazon',          'amazon@apl',        'Shopping'),
  ('Flipkart',        'flipkart@axisbank', 'Shopping'),
  ('Myntra',          'myntra@icici',      'Shopping'),
  ('Nykaa',           'nykaa@ybl',         'Shopping'),
  ('Airtel',          'airtel@icici',      'Bills and Utilities'),
  ('Jio',             'jio@sbi',           'Bills and Utilities'),
  ('Tata Power',      'tatapower@hdfcbank','Bills and Utilities'),
  ('BESCOM',          'bescom@ybl',        'Bills and Utilities'),
  ('Netflix',         'netflix@icici',     'Entertainment'),
  ('BookMyShow',      'bookmyshow@ybl',    'Entertainment'),
  ('Spotify',         'spotify@icici',     'Entertainment'),
  ('Indian Oil',      'iocl@sbi',          'Fuel'),
  ('HP Petrol',       'hppay@icici',       'Fuel'),
  ('Apollo Pharmacy', 'apollo@ybl',        'Health'),
  ('1mg',             'onemg@axisbank',    'Health'),
  ('PharmEasy',       'pharmeasy@ybl',     'Health')
) AS m(name, vpa, cat)
JOIN categories c ON c.name = m.cat
ON CONFLICT (lower(name)) DO NOTHING;
