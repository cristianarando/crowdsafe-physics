# Authors and Acknowledgments

## Maintainer & Primary Author

- **Cristian Arando** (`@cristianarando`) — Creator, maintainer, physics engine,
  web workbench, empirical integration, documentation, and testing.

## Scientific Model Reference

The social-force equations implemented here follow:

- Helbing, D., Farkas, I., & Vicsek, T. (2000). *Simulating dynamical features
  of escape panic.* Nature, 407, 487–490. https://doi.org/10.1038/35035023
- Johansson, A., Helbing, D., & Shukla, P. K. (2007). *Specification of the
  social force pedestrian model by evolutionary adjustment to video tracking
  data.* Advances in Complex Systems, 10(sup02), 271–288. (Adapted here with
  circular-distance desired-direction angular weighting.)
- Steffen, B., & Seyfried, A. (2010). *Methods for measuring pedestrian density,
  flow, velocity and direction with spatial resolution.* Physica A, 389(9),
  1902–1910. (Bounded Voronoi personal-space density formulation.)

## Third-Party Experimental Data

The raw HERMES bottleneck trajectories bundled in `data/experimental/hermes/`
are authored and distributed separately under CC BY 4.0:

- Seyfried, A., Boltes, M., Holl, S., Rupprecht, T., & Winkens, A. (2009).
  *HERMES bottleneck experiment.* Forschungszentrum Jülich Pedestrian Dynamics
  Data Archive / University of Wuppertal.
  DOI: https://doi.org/10.34735/ped.2009.6
  License: https://creativecommons.org/licenses/by/4.0/

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for licensing boundaries.
