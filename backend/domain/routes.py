from domain.demolitions_api import router as demolitions
from domain.brick_stacks_api import router as brick_stacks
from domain.rack_candidates_api import router as rack_candidates
from domain.rack_merges_api import router as rack_merges
from domain.brick_stock_api import router as brick_stock

routers = (demolitions, brick_stacks, rack_candidates, rack_merges, brick_stock,)
