## Mechanical engineering checklist

* Identify the governing standards (e.g. ASHRAE 90.1/62.1, NFPA, the manufacturer's data) and design conditions.
* Cooling and heating: loads (sensible and latent), airflow or water flow from the load, equipment capacity at design conditions, redundancy (N+1 etc.).
* Routing (ducts, pipes, cable trays): keep clearances, avoid every clash, respect bend radii and slopes, and check the result programmatically against the model geometry.
* Equipment equivalency: compare capacity, efficiency, dimensions, weight, power and connections line by line against the basis-of-design unit.
* Storage tanks and service life: corrosion allowance, measured vs minimum thickness, remaining life = (t\_actual − t\_min) / corrosion rate.
* Fire tests and validation: compare the simulation with the test data point by point; report error metrics and whether they meet the acceptance criteria.
* Check ventilation and indoor air quality requirements, including outdoor air rates, exhaust and maintenance access.
